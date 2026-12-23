using System;
using System.Diagnostics;
using System.Reflection;
using System.Security.Principal;
using System.ServiceProcess;
using System.Threading;

[assembly: AssemblyTitle("DS4AnyGame Bridge")]
[assembly: AssemblyDescription("Controller-specific local bridge for DualSense")]

namespace DS4AnyGame.Bridge
{
    internal sealed class Service : ServiceBase
    {
        readonly ManualResetEvent shutdown = new ManualResetEvent(false);
        Thread worker;
        LocalPipe pipe;

        Service()
        {
            ServiceName = Protocol.Name;
            CanShutdown = true;
            AutoLog = false;
        }

        protected override void OnStart(string[] args)
        {
            if (args.Length != 0 || !WindowsIdentity.GetCurrent().IsSystem ||
                !String.Equals(Assembly.GetExecutingAssembly().Location, Windows.ServiceFile,
                    StringComparison.OrdinalIgnoreCase))
                throw new Refused("INVALID_SERVICE");
            ProtectedStore.CheckDirectory();
            var pad = Binding.Load(Windows.BindingFile);
            var clock = Stopwatch.StartNew();
            var lease = new ControllerLease(pad, new Vds(pad, Upstream.Exchange, Physical.Check),
                new Receipt(Windows.ReceiptFile, pad, Generation.Current), () => clock.Elapsed.TotalSeconds, Windows.Alive);
            shutdown.Reset();
            pipe = new LocalPipe(Protocol.Pipe, pad, lease, shutdown);
            worker = new Thread(ProcessRequests) { IsBackground = true, Name = "DS4AnyGame local bridge" };
            worker.Start();
        }

        void ProcessRequests()
        {
            using (pipe) pipe.Run();
        }

        protected override void OnStop()
        {
            shutdown.Set();
            if (worker != null && !worker.Join(TimeSpan.FromSeconds(12)))
            {
                try { RequestAdditionalTime(12000); }
                catch (InvalidOperationException) { /* shutdown already requested */ }
                if (!worker.Join(TimeSpan.FromSeconds(10))) ExitCode = 1053;
            }
        }

        protected override void OnShutdown() { OnStop(); }

        static void Main()
        {
            ServiceBase.Run(new Service());
        }
    }
}
