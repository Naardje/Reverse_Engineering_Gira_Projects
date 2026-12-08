// Two compatibility fixes for wine-mono, so that Expert 4.13's QuadConfig (config.exe, transfer.exe) runs under Wine.
// Built and run by expert_env.py with wine-mono's own C# compiler and Mono.Cecil; it reads one assembly of wine-mono
// and writes a fixed copy, which expert_env.py puts in place (keeping the original). Nothing of Gira is changed.
//
//   mono_fix.exe rsa  <mscorlib.dll in>  <out>   RSACryptoServiceProvider.GetHashNameFromOID also takes a hash
//       algorithm name ("SHA1"), as .NET does: it begins with  oid = CryptoConfig.MapNameToOID(oid) ?? oid;
//       Mono throws "SHA1 is an unsupported hash algorithm for RSA signing" when a component verifies a signature
//       with VerifyHash(hash, "SHA1", signature) (QuadConfig's property grid does, for its licence).
//   mono_fix.exe winforms  <System.Windows.Forms.dll in>  <out>   adds the resource "System.Windows.Forms.resources"
//       with the property grid's toolbar texts. .NET's System.Windows.Forms carries its UI strings there and Mono's
//       has none, so reading one fails with MissingManifestResourceException. Other keys read as null, as .NET
//       returns for a key it does not have.
//
// Exit status: 0 fixed copy written, 2 already fixed (nothing written), 3 the method or assembly was not as expected.
using System;
using System.IO;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;

class MonoFix {
    static int Main(string[] a) {
        if (a.Length != 3) { Console.Error.WriteLine("usage: mono_fix.exe rsa|winforms IN OUT"); return 1; }
        var resolver = new DefaultAssemblyResolver();
        string dir = Path.GetDirectoryName(Path.GetFullPath(a[1]));
        resolver.AddSearchDirectory(dir);
        foreach (var d in Directory.GetDirectories(dir, "*", SearchOption.AllDirectories)) resolver.AddSearchDirectory(d);
        var asm = AssemblyDefinition.ReadAssembly(a[1], new ReaderParameters { AssemblyResolver = resolver });
        int rc = a[0] == "rsa" ? Rsa(asm.MainModule) : a[0] == "winforms" ? WinForms(asm.MainModule) : 1;
        if (rc == 0) { asm.Write(a[2]); Console.WriteLine("fixed"); }
        else if (rc == 2) Console.WriteLine("already fixed");
        return rc;
    }

    static int Rsa(ModuleDefinition m) {
        var rsa = m.GetType("System.Security.Cryptography.RSACryptoServiceProvider");
        var meth = rsa == null ? null : rsa.Methods.FirstOrDefault(x => x.Name == "GetHashNameFromOID" && x.Parameters.Count == 1);
        var cfg = m.GetType("System.Security.Cryptography.CryptoConfig");
        var map = cfg == null ? null : cfg.Methods.FirstOrDefault(x => x.Name == "MapNameToOID" && x.Parameters.Count == 1);
        if (meth == null || map == null || !meth.HasBody) { Console.Error.WriteLine("method not found"); return 3; }
        var ins = meth.Body.Instructions;
        if (ins.Count > 1 && ins[1].OpCode == OpCodes.Call && ins[1].Operand is MethodReference
            && ((MethodReference)ins[1].Operand).Name == "MapNameToOID") return 2;
        var il = meth.Body.GetILProcessor();
        var first = ins[0];
        var arg = meth.Parameters[0];
        var store = il.Create(OpCodes.Starg_S, arg);
        foreach (var i in new[] { il.Create(OpCodes.Ldarg_1), il.Create(OpCodes.Call, map), il.Create(OpCodes.Dup),
                                  il.Create(OpCodes.Brtrue_S, store), il.Create(OpCodes.Pop), il.Create(OpCodes.Ldarg_1),
                                  store })
            il.InsertBefore(first, i);
        meth.Body.MaxStackSize = Math.Max(meth.Body.MaxStackSize, 2);
        return 0;
    }

    static int WinForms(ModuleDefinition m) {
        if (m.Resources.Any(r => r.Name == "System.Windows.Forms.resources")) return 2;
        var ms = new MemoryStream();
        var w = new System.Resources.ResourceWriter(ms);
        w.AddResource("PBRSToolTipCategorized", "Categorized");
        w.AddResource("PBRSToolTipAlphabetic", "Alphabetical");
        w.AddResource("PBRSToolTipProperties", "Properties");
        w.AddResource("PBRSToolTipEvents", "Events");
        w.AddResource("PBRSToolTipPropertyPages", "Property Pages");
        w.Generate();
        m.Resources.Add(new EmbeddedResource("System.Windows.Forms.resources", ManifestResourceAttributes.Public, ms.ToArray()));
        w.Close();
        return 0;
    }
}
