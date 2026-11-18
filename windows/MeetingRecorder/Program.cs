using System.Collections.Concurrent;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Threading.Channels;
using NAudio.CoreAudioApi;
using NAudio.Wave;

static class Program
{
    static async Task<int> Main(string[] args)
    {
        try
        {
            if (args.FirstOrDefault() is "models" or "transcribe")
                return await RunPython(args);
            if (args.Contains("--self-test")) { SelfTest(); return 0; }
            if (args.Contains("--help"))
            {
                Console.WriteLine("Windows capture prototype: meeting-recorder [record] [--meters] [--no-transcribe] [--model NAME] [output-directory]\nOther commands: models list, models download NAME, models use NAME, transcribe FILE [--model NAME] [--split-channels].\nControl-C stops and saves. --list-devices lists endpoints. Audible monitoring is pending.");
                return 0;
            }
            if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("WASAPI capture requires Windows.");
            using var devices = new MMDeviceEnumerator();
            if (args.Contains("--list-devices"))
            {
                foreach (var device in devices.EnumerateAudioEndPoints(DataFlow.All, DeviceState.Active))
                    using (device) Console.WriteLine($"{device.DataFlow}: {device.FriendlyName}");
                return 0;
            }
            bool meters = args.Contains("--meters"), transcribe = !args.Contains("--no-transcribe");
            var positional = args.Where(a => a != "--meters" && a != "--no-transcribe").ToList();
            if (positional.FirstOrDefault() == "record") positional.RemoveAt(0);
            string? selectedModel = null;
            int modelIndex = positional.IndexOf("--model");
            if (modelIndex >= 0)
            {
                if (modelIndex + 1 >= positional.Count || !new[] { "small", "medium", "large-v3" }.Contains(positional[modelIndex + 1]))
                    throw new ArgumentException("--model requires small, medium or large-v3.");
                selectedModel = positional[modelIndex + 1];
                positional.RemoveRange(modelIndex, 2);
            }
            if (positional.Count > 1 || positional.Any(a => a.StartsWith("--")))
                throw new ArgumentException("Use --help for supported arguments.");
            string parent = positional.FirstOrDefault() ?? Environment.GetEnvironmentVariable("MEETING_RECORDER_RECORDINGS") ?? Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Meeting Recordings");
            string session = await Record(devices, parent, meters);
            if (transcribe)
            {
                var command = new List<string> { "transcribe", session };
                if (selectedModel != null) command.AddRange(["--model", selectedModel]);
                if (await RunPython(command) != 0)
                    throw new IOException($"Audio saved at {session}. Transcription failed; retry with meeting-recorder transcribe.");
            }
            return 0;
        }
        catch (Exception error) { Console.Error.WriteLine("Error: " + error.Message); return 1; }
    }

    static async Task<int> RunPython(IEnumerable<string> arguments)
    {
        string root = AppContext.BaseDirectory;
        bool bundled = File.Exists(Path.Combine(root, "python", "python.exe"));
        string python = bundled ? Path.Combine(root, "python", "python.exe")
                                : Path.Combine(root, ".venv", "Scripts", "python.exe");
        string script = Path.Combine(root, "transcribe.py");
        if (!File.Exists(python) || !File.Exists(script))
            throw new IOException("Run the installer to set up the Python environment.");
        var start = new ProcessStartInfo(python) { UseShellExecute = false };
        if (bundled)
        {
            if (!start.Environment.ContainsKey("MEETING_RECORDER_MODEL_DIR"))
                start.Environment["MEETING_RECORDER_MODEL_DIR"] = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Meeting Transcriber", "models");
            if (!start.Environment.ContainsKey("MEETING_RECORDER_DIARIZATION_DIR"))
                start.Environment["MEETING_RECORDER_DIARIZATION_DIR"] = Path.Combine(root, "models");
        }
        start.ArgumentList.Add(script);
        foreach (var argument in arguments) start.ArgumentList.Add(argument);
        using var process = Process.Start(start) ?? throw new IOException("Could not start Python.");
        await process.WaitForExitAsync();
        return process.ExitCode;
    }

    static long Clock() => (long)(Stopwatch.GetTimestamp() * (10000000.0 / Stopwatch.Frequency));
    static long Frame(long time, long origin) => (long)Math.Round((time - origin) * (Session.Rate / 10000000.0));

    [SupportedOSPlatform("windows")]
    static async Task<string> Record(MMDeviceEnumerator devices, string parent, bool meters)
    {
        using var input = devices.GetDefaultAudioEndpoint(DataFlow.Capture, Role.Multimedia);
        using var output = devices.GetDefaultAudioEndpoint(DataFlow.Render, Role.Multimedia);
        using var session = new Session(parent, new { input = input.FriendlyName, output = output.FriendlyName });
        var queue = Channel.CreateBounded<Packet>(256);
        var errors = new ConcurrentQueue<string>();
        var stopped = new CancellationTokenSource();
        ConsoleCancelEventHandler handler = (_, e) => { e.Cancel = true; stopped.Cancel(); };
        Console.CancelKeyPress += handler;
        WasapiRecorder? mic = null, system = null;
        long origin = Clock();
        var clocks = new CaptureClock[] { new(), new() };
        var warnings = new ConcurrentQueue<string>();
        try
        {
            mic = new WasapiRecorderBuilder().WithDevice(input)
                .WithFormat(WaveFormat.CreateIeeeFloatWaveFormat(Session.Rate, 2)).Build();
            system = new WasapiRecorderBuilder().WithDevice(output).WithLoopbackCapture()
                .WithFormat(WaveFormat.CreateIeeeFloatWaveFormat(Session.Rate, 2)).Build();
            foreach (var recorder in new[] { mic, system })
                if (recorder.WaveFormat.SampleRate != Session.Rate || recorder.WaveFormat.Channels != 2
                    || recorder.WaveFormat.Encoding != WaveFormatEncoding.IeeeFloat)
                    throw new IOException("Device did not accept stereo 48 kHz Float32 capture.");
            var received = new bool[2];
            void Receive(int source, ReadOnlySpan<byte> bytes, AudioClientBufferFlags flags, long deviceFrame, long qpc)
            {
                if ((flags & AudioClientBufferFlags.TimestampError) != 0)
                { errors.Enqueue("WASAPI reported an invalid timestamp."); return; }
                if ((flags & AudioClientBufferFlags.DataDiscontinuity) != 0 && received[source])
                    errors.Enqueue("WASAPI reported a recording discontinuity.");
                received[source] = true;
                if (bytes.Length % 8 != 0) { errors.Enqueue("Unexpected PCM packet size."); return; }
                if (bytes.Length == 0) return;
                long start;
                bool estimated = clocks[source].EstimatedAlignment;
                try { start = clocks[source].Map(qpc, deviceFrame, Clock(), bytes.Length / 8, origin); }
                catch (Exception e) { errors.Enqueue(e.Message); return; }
                if (!estimated && clocks[source].EstimatedAlignment)
                    warnings.Enqueue($"{(source == 0 ? "Mic" : "System")}: driver timestamps are unusable. Recording with estimated cross-track alignment; check synchronization before relying on it.");
                var samples = MemoryMarshal.Cast<byte, float>(bytes).ToArray();
                if ((flags & AudioClientBufferFlags.Silent) != 0) Array.Clear(samples);
                if (!queue.Writer.TryWrite(new Packet(source, start, samples)))
                    errors.Enqueue("Recording queue overflow.");
            }
            mic.DataAvailable += (bytes, flags, device, qpc) => Receive(0, bytes, flags, device, qpc);
            system.DataAvailable += (bytes, flags, device, qpc) => Receive(1, bytes, flags, device, qpc);
            mic.RecordingStopped += (_, e) => { if (e.Exception != null) errors.Enqueue(e.Exception.Message); else if (!stopped.IsCancellationRequested) errors.Enqueue("Audio source stopped unexpectedly."); };
            system.RecordingStopped += (_, e) => { if (e.Exception != null) errors.Enqueue(e.Exception.Message); else if (!stopped.IsCancellationRequested) errors.Enqueue("Audio source stopped unexpectedly."); };
            origin = Clock();
            mic.StartRecording();
            system.StartRecording();
            Console.WriteLine($"Recording to {session.DirectoryPath}\nMic: {input.FriendlyName}\nSystem: {output.FriendlyName}\nPress Control-C to finish.");
            long checkpoint = 0;
            while (!stopped.IsCancellationRequested)
            {
                await Task.Delay(100);
                while (warnings.TryDequeue(out var warning)) Console.Error.WriteLine("\nWarning: " + warning);
                if (errors.TryDequeue(out var error)) throw new IOException(error);
                using var currentInput = devices.GetDefaultAudioEndpoint(DataFlow.Capture, Role.Multimedia);
                using var currentOutput = devices.GetDefaultAudioEndpoint(DataFlow.Render, Role.Multimedia);
                if (currentInput.ID != input.ID || currentOutput.ID != output.ID)
                    throw new IOException("Default audio device changed; start a new session.");
                while (queue.Reader.TryRead(out var packet)) session.Add(packet);
                long frame = Frame(Clock(), origin);
                session.FlushTo(Math.Max(0, frame - Session.Rate));
                if (frame - checkpoint >= Session.Rate * 5) { session.Report("incomplete", timing: clocks); checkpoint = frame; }
                if (meters && !Console.IsOutputRedirected)
                    Console.Write($"\r{session.Frames / Session.Rate}s saved | Mic {session.Peaks[0]:F3} | System {session.Peaks[1]:F3} | Mix {session.Peaks[2]:F3}   ");
            }
            long end = Frame(Clock(), origin);
            await mic.DisposeAsync(); mic = null;
            await system.DisposeAsync(); system = null;
            if (errors.TryDequeue(out var finalError)) throw new IOException(finalError);
            while (queue.Reader.TryRead(out var packet)) session.Add(packet);
            session.FlushTo(end);
            if (session.Health.Any(h => h.Packets == 0))
                throw new IOException("A source supplied no buffers. Play system audio during the test.");
            session.Dispose();
            session.Report("complete", timing: clocks);
            Console.WriteLine($"\nSaved {session.Frames} frames per track.");
            return session.DirectoryPath;
        }
        catch (Exception error)
        {
            session.Report("incomplete", error.Message, clocks);
            throw new IOException($"Audio retained at {session.DirectoryPath}. {error.Message}", error);
        }
        finally
        {
            if (mic != null) await mic.DisposeAsync();
            if (system != null) await system.DisposeAsync();
            Console.CancelKeyPress -= handler;
            stopped.Dispose();
        }
    }

    static void SelfTest()
    {
        CaptureClock.SelfTest();
        string root = Path.Combine(Path.GetTempPath(), "meeting-check-" + Path.GetRandomFileName());
        try
        {
            using var session = new Session(root, new { test = true });
            session.Add(new Packet(0, 0, [1, 1, 1, 1]));
            session.Add(new Packet(1, 1, [-1, 1]));
            session.FlushTo(3);
            session.Dispose();
            var mix = File.ReadAllBytes(Path.Combine(session.DirectoryPath, "mix.caf"));
            var values = MemoryMarshal.Cast<byte, float>(mix.AsSpan(68)).ToArray();
            if (!values.SequenceEqual(new float[] { .5f, .5f, 0, 1, 0, 0 }))
                throw new Exception("Mix/offset/silence check failed.");
            if (session.Frames != 3 || session.Health[1].FirstFrame != 1)
                throw new Exception("Timeline check failed.");
            session.Report("complete");
            Console.WriteLine("Windows recording core checks passed.");
        }
        finally { Directory.Delete(root, true); }
    }
}
