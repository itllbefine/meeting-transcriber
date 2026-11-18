using System.Buffers.Binary;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

record Packet(int Source, long Start, float[] Samples);
sealed class SourceHealth
{
    public long Packets { get; set; }
    public long? FirstFrame { get; set; }
    public long? LastFrame { get; set; }
    public long MissingFramesBetweenPackets { get; set; }
    public long OverlappingFrames { get; set; }
}

sealed class Session : IDisposable
{
    public const int Rate = 48000;
    public string DirectoryPath { get; }
    public long Frames { get; private set; }
    public SourceHealth[] Health { get; } = [new(), new()];
    public float[] Peaks { get; } = new float[3];
    private readonly List<Packet>[] pending = [new(), new()];
    private readonly List<BinaryWriter> writers = new();
    private readonly DateTimeOffset started = DateTimeOffset.Now;
    private readonly object routes;
    private static readonly string[] names = ["mic.caf", "system.caf", "mix.caf"];

    public Session(string parent, object routes)
    {
        this.routes = routes;
        Directory.CreateDirectory(parent);
        string staging = Path.Combine(parent, ".starting-" + Path.GetRandomFileName());
        Directory.CreateDirectory(staging);
        string name = "meeting-" + DateTime.Now.ToString("yyyy-MM-dd_HH-mm-ss");
        string candidate = Path.Combine(parent, name);
        int suffix = 2;
        try
        {
            while (true)
            {
                try { Directory.Move(staging, candidate); break; }
                catch (IOException) when (Directory.Exists(candidate) || File.Exists(candidate))
                { candidate = Path.Combine(parent, name + "-" + suffix++); }
            }
        }
        finally { if (Directory.Exists(staging)) Directory.Delete(staging); }
        DirectoryPath = candidate;
        try
        {
            Report("incomplete");
            foreach (string nameInSession in names)
            {
                var writer = new BinaryWriter(new FileStream(Path.Combine(candidate, nameInSession), FileMode.CreateNew));
                writers.Add(writer);
                writer.Write(Encoding.ASCII.GetBytes("caff"));
                writer.Write(BinaryPrimitives.ReverseEndianness((ushort)1));
                writer.Write((ushort)0);
                writer.Write(Encoding.ASCII.GetBytes("desc"));
                writer.Write(BinaryPrimitives.ReverseEndianness(32L));
                writer.Write(BinaryPrimitives.ReverseEndianness(BitConverter.DoubleToInt64Bits(Rate)));
                writer.Write(Encoding.ASCII.GetBytes("lpcm"));
                foreach (uint value in new uint[] { 3, 8, 1, 2, 32 })
                    writer.Write(BinaryPrimitives.ReverseEndianness(value));
                writer.Write(Encoding.ASCII.GetBytes("data"));
                writer.Write(-1L); // Open-ended data survives an interrupted recording.
                writer.Write(0U);
            }
        }
        catch { Dispose(); throw; }
    }

    public void Add(Packet packet)
    {
        long end = packet.Start + packet.Samples.Length / 2;
        if (end <= 0) return;
        if (packet.Start < Frames && Frames != 0)
            throw new IOException("Audio arrived later than the one-second recording buffer.");
        var health = Health[packet.Source];
        long skip = Math.Max(0, -packet.Start);
        if (health.LastFrame is long last)
        {
            health.MissingFramesBetweenPackets += Math.Max(0, packet.Start - last);
            health.OverlappingFrames += Math.Max(0, last - packet.Start);
            skip = Math.Max(skip, last - packet.Start);
        }
        health.Packets++;
        health.FirstFrame ??= packet.Start;
        health.LastFrame = Math.Max(health.LastFrame ?? end, end);
        if (skip < packet.Samples.Length / 2)
            pending[packet.Source].Add(new Packet(packet.Source, packet.Start + skip, packet.Samples[(int)(skip * 2)..]));
    }

    public void FlushTo(long end)
    {
        while (Frames < end)
        {
            long stop = Math.Min(end, Frames + 4096);
            var tracks = new float[][] { new float[(stop - Frames) * 2], new float[(stop - Frames) * 2], new float[(stop - Frames) * 2] };
            for (int source = 0; source < 2; source++)
            {
                foreach (var packet in pending[source])
                {
                    long first = Math.Max(Frames, packet.Start);
                    long last = Math.Min(stop, packet.Start + packet.Samples.Length / 2);
                    if (last <= first) continue;
                    Array.Copy(packet.Samples, (first - packet.Start) * 2, tracks[source], (first - Frames) * 2, (last - first) * 2);
                }
                pending[source].RemoveAll(p => p.Start + p.Samples.Length / 2 <= stop);
            }
            for (int i = 0; i < tracks[2].Length; i++)
                tracks[2][i] = tracks[0][i] * 0.5f + tracks[1][i] * 0.5f;
            for (int source = 0; source < 3; source++)
            {
                writers[source].Write(MemoryMarshal.AsBytes(tracks[source].AsSpan()));
                Peaks[source] = tracks[source].Max(v => Math.Abs(v));
            }
            Frames = stop;
        }
        foreach (var writer in writers) writer.Flush();
    }

    public void Report(string state, string? reason = null, CaptureClock[]? timing = null)
    {
        var manifest = new
        {
            version = 1, state, started, sampleRate = Rate,
            framesWrittenPerTrack = Frames, files = names, routes, reason, timing,
            sources = new { mic = Health[0], system = Health[1] }
        };
        string path = Path.Combine(DirectoryPath, "session.json");
        File.WriteAllText(path + ".tmp", JsonSerializer.Serialize(manifest, new JsonSerializerOptions
        { WriteIndented = true, PropertyNamingPolicy = JsonNamingPolicy.CamelCase }));
        File.Move(path + ".tmp", path, true);
    }

    public void Dispose()
    {
        foreach (var writer in writers) writer.Dispose();
        writers.Clear();
    }
}
