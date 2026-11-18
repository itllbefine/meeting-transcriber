// WASAPI timestamps use 100 ns units; device positions use audio frames.
// If a driver supplies unusable QPC values, keep one fixed device-position
// anchor rather than assigning every packet a jittery callback arrival time.
sealed class CaptureClock
{
    public bool EstimatedAlignment { get; private set; }
    public long InvalidTimestampPackets { get; private set; }
    public long? FirstQpc100ns { get; private set; }
    public long? FirstArrival100ns { get; private set; }
    private long? anchorDevice;
    private long anchorFrame;
    private long lastDevice;

    public long Map(long qpc100ns, long deviceFrame, long arrival100ns, int frames, long origin100ns)
    {
        if (deviceFrame < 0 || frames <= 0)
            throw new IOException("Invalid audio device frame position or packet length.");
        if (anchorDevice.HasValue && deviceFrame < lastDevice)
            throw new IOException("Audio device frame counter moved backwards; start a new recording.");
        FirstQpc100ns ??= qpc100ns;
        FirstArrival100ns ??= arrival100ns;
        bool valid = qpc100ns > 0 && Math.Abs((double)qpc100ns - arrival100ns) <= 40000000;
        if (!valid) InvalidTimestampPackets++;
        if (!anchorDevice.HasValue)
        {
            anchorDevice = deviceFrame;
            anchorFrame = valid ? Frame(qpc100ns, origin100ns)
                                : Math.Max(0, Frame(arrival100ns, origin100ns) - frames);
        }
        if (!valid) EstimatedAlignment = true;
        long start = EstimatedAlignment ? checked(anchorFrame + deviceFrame - anchorDevice.Value)
                                        : Frame(qpc100ns, origin100ns);
        if (!EstimatedAlignment)
        {
            // Keep the most recent trusted anchor for a later timestamp failure.
            anchorDevice = deviceFrame;
            anchorFrame = start;
        }
        lastDevice = deviceFrame;
        if (Math.Abs((double)start - Frame(arrival100ns, origin100ns)) > Session.Rate * 4)
            throw new IOException("Audio device frame clock diverged from recording time; start a new recording.");
        return start;
    }

    public static long Frame(long time100ns, long origin100ns) =>
        (long)Math.Round((time100ns - origin100ns) * (Session.Rate / 10000000.0));

    public static void SelfTest()
    {
        const long origin = 100000000000;
        var valid = new CaptureClock();
        if (valid.Map(origin + 100000, 0, origin + 200000, 480, origin) != 480 || valid.EstimatedAlignment)
            throw new Exception("Valid QPC alignment failed.");
        foreach (long bad in new[] { 0L, origin - 50000000, origin + 50000000 })
        {
            var fallback = new CaptureClock();
            if (fallback.Map(bad, 1200, origin + 200000, 480, origin) != 480 || !fallback.EstimatedAlignment)
                throw new Exception("Invalid QPC fallback failed.");
            // Callback jitter must not move the timeline, and device gaps survive.
            if (fallback.Map(bad, 2160, origin + 500000, 480, origin) != 1440)
                throw new Exception("Device gap preservation failed.");
            if (fallback.Map(origin + 400000, 2640, origin + 600000, 480, origin) != 1920)
                throw new Exception("Recovered QPC must not reanchor estimated recording.");
            try { fallback.Map(bad, 0, origin + 700000, 480, origin); }
            catch (IOException) { continue; }
            throw new Exception("Device counter reset was not rejected.");
        }
        if (valid.Map(0, 480, origin + 400000, 480, origin) != 960)
            throw new Exception("Fallback failed to retain last trusted alignment.");
    }
}
