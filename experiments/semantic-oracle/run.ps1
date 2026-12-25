# Run every composed program once in the running LabVIEW over ActiveX and write actual.json.
#   run.ps1 -Dir <folder>          attaches only, starts and stops no LabVIEW
#   run.ps1 -Dir <folder> -LoadOnly   reads the execution state and runs nothing (foreign VIs)
#   run.ps1 -Dir <folder> -Defaults   reads the values a VI loads with and runs nothing (foreign VIs)
#   run.ps1 -Dir <folder> -Jobs       jobs.json there names the runs, inputs set first (edit_run.py):
#                                     {"name": {"path": <vi>, "set": {control: value}, "read": [indicator, ...]}}
param([Parameter(Mandatory=$true)][string]$Dir, [int]$TimeoutMs = 5000, [switch]$LoadOnly, [switch]$Defaults, [switch]$Jobs)
Add-Type -TypeDefinition @'
using System; using System.Collections; using System.Collections.Generic; using System.Globalization; using System.IO; using System.Reflection; using System.Runtime.InteropServices; using System.Text; using System.Threading;
public static class Oracle {
  static object Do(object o, string n, BindingFlags f, params object[] a) {
    try { return o.GetType().InvokeMember(n, f, null, o, a, CultureInfo.InvariantCulture); }
    catch (TargetInvocationException e) { throw e.InnerException ?? e; } }
  static string Q(string s) { var b = new StringBuilder("\""); foreach (char c in s) { if (c == '"' || c == '\\') b.Append('\\').Append(c); else if (c < 32 || c > 126) b.AppendFormat("\\u{0:x4}", (int)c); else b.Append(c); } return b.Append('"').ToString(); }
  static string J(object v) {
    if (v == null) return "null"; if (v is string) return Q((string)v); if (v is bool) return (bool)v ? "true" : "false";
    if (v is double) { double d = (double)v; return double.IsNaN(d) ? "\"nan\"" : double.IsInfinity(d) ? (d > 0 ? "\"inf\"" : "\"-inf\"") : d.ToString("R", CultureInfo.InvariantCulture); }
    if (v is float) return J((double)(float)v);
    if (v is Array && ((Array)v).Rank == 2) { var m = (Array)v; var rows = new List<string>(); for (int i = m.GetLowerBound(0); i <= m.GetUpperBound(0); i++) { var c = new List<string>(); for (int k = m.GetLowerBound(1); k <= m.GetUpperBound(1); k++) c.Add(J(m.GetValue(i, k))); rows.Add("[" + string.Join(",", c) + "]"); } return "[" + string.Join(",", rows) + "]"; }
    if (v is Array) { var l = new List<string>(); foreach (object x in (Array)v) l.Add(J(x)); return "[" + string.Join(",", l) + "]"; }
    string s = Convert.ToString(v, CultureInfo.InvariantCulture); return v.GetType().IsPrimitive ? s : Q(s); }   // a date, a currency
  static object V(object v) {      // what ConvertFrom-Json made of a value -> what SetControlValue takes
    if (v is decimal || v is long) return Convert.ToDouble(v); var a = v as object[]; if (a == null) return v; var x = Array.ConvertAll(a, V);
    if (x.Length > 0 && Array.TrueForAll(x, e => e is string)) return Array.ConvertAll(x, e => (string)e); if (x.Length > 0 && Array.TrueForAll(x, e => e is bool)) return Array.ConvertAll(x, e => (bool)e);
    return Array.ConvertAll(x, e => Convert.ToDouble(e)); }
  public static string Run(string dir, Dictionary<string, string[]> want, int timeout, bool loadOnly, bool defaults, Dictionary<string, string> path, Dictionary<string, Hashtable> set) {
    object lv = Activator.CreateInstance(Type.GetTypeFromProgID("LabVIEW.Application")); var all = new List<string>();
    foreach (var kv in want) {
      string body; object vi = null; File.WriteAllText(Path.Combine(dir, "last.txt"), kv.Key);   // before it loads: the one that kills LabVIEW is named
      try {
        vi = Do(lv, "GetVIReference", BindingFlags.InvokeMethod, path.ContainsKey(kv.Key) ? path[kv.Key] : Path.Combine(dir, kv.Key + ".vi"), "", false, 0);
        int st = Convert.ToInt32(Do(vi, "ExecState", BindingFlags.GetProperty));
        if (st == 0) body = "\"state\":\"broken\"";
        else if (loadOnly) body = "\"state\":\"executable\"";
        else {
          int t0 = Environment.TickCount; bool late = false; if (set.ContainsKey(kv.Key)) foreach (DictionaryEntry c in set[kv.Key]) Do(vi, "SetControlValue", BindingFlags.InvokeMethod, (string)c.Key, V(c.Value));
          if (!defaults) Do(vi, "Run", BindingFlags.InvokeMethod, true);
          while (!defaults && Convert.ToInt32(Do(vi, "ExecState", BindingFlags.GetProperty)) > 1) { if (Environment.TickCount - t0 > timeout) { Do(vi, "Abort", BindingFlags.InvokeMethod); late = true; break; } Thread.Sleep(2); }
          var l = new List<string>();
          foreach (string o in kv.Value) { string x; try { x = J(Do(vi, "GetControlValue", BindingFlags.InvokeMethod, o)); } catch (Exception e) { x = "{\"error\":" + Q(e.Message) + "}"; } l.Add(Q(o) + ":" + x); }
          body = "\"state\":" + (late ? "\"timeout\"" : defaults ? "\"executable\"" : "\"ran\"") + ",\"outputs\":{" + string.Join(",", l) + "}";
        }
      } catch (Exception e) { body = "\"state\":\"error\",\"message\":" + Q(e.Message); }
      if (vi != null) Marshal.FinalReleaseComObject(vi);
      all.Add(Q(kv.Key) + ":{" + body + "}");
      if (System.Diagnostics.Process.GetProcessesByName("LabVIEW").Length == 0) { foreach (string f in Directory.GetFiles(Path.GetTempPath(), "LabVIEW_*_cur.txt")) try { File.Copy(f, Path.Combine(dir, "crash_" + Path.GetFileName(f)), true); } catch (IOException) { } all.Add("\"_died\":{\"state\":\"LabVIEW gone after " + kv.Key + "\"}"); break; }
    }
    return "{" + string.Join(",\n", all) + "}"; } }
'@
$Dir = (Resolve-Path $Dir).Path
$want = New-Object 'System.Collections.Generic.Dictionary[string,string[]]'
$path = New-Object 'System.Collections.Generic.Dictionary[string,string]'; $set = New-Object 'System.Collections.Generic.Dictionary[string,Collections.Hashtable]'
if ($Jobs) {
  foreach ($p in (Get-Content "$Dir\jobs.json" -Raw -Encoding UTF8 | ConvertFrom-Json).PSObject.Properties) {
    $h = @{}; foreach ($c in $p.Value.set.PSObject.Properties) { $h[$c.Name] = $c.Value }
    $want[$p.Name] = [string[]]@($p.Value.read); $path[$p.Name] = $p.Value.path; $set[$p.Name] = $h }
} else {
  $exp = if (-not $LoadOnly) { Get-Content "$Dir\expected.json" -Raw | ConvertFrom-Json }
  $ok = (Get-Content "$Dir\composed.json" -Raw | ConvertFrom-Json).ok
  foreach ($n in $ok) { $o = @(); if (-not $LoadOnly) { $o = @($exp.$n.outputs.PSObject.Properties.Name) }; $want[$n] = [string[]]$o }
}
# one run at a time: several sessions share the one LabVIEW
$lock = New-Object Threading.Mutex($false, 'Local\LabVIEWMCP.SemanticOracle')
try { [void]$lock.WaitOne() } catch [Threading.AbandonedMutexException] { }
# asked AFTER the wait: with none running, ActiveX would start a LabVIEW of its own and quit it at the end (2026-12-24)
if (-not (Get-Process LabVIEW -ErrorAction SilentlyContinue)) { $lock.ReleaseMutex(); throw 'No LabVIEW is running.' }
$sw = [Diagnostics.Stopwatch]::StartNew()
try { [IO.File]::WriteAllText("$Dir\actual.json", [Oracle]::Run($Dir, $want, $TimeoutMs, [bool]$LoadOnly, [bool]$Defaults, $path, $set)) } finally { $lock.ReleaseMutex() }
"ran $($want.Count) programs in $([int]$sw.Elapsed.TotalSeconds) s"
