// Reads HS Experte's check result: status bar ("Gefundene Fehler: n") and the "Meldungen" list view rows.
using System; using System.Text; using System.Runtime.InteropServices; using System.Collections.Generic;
class C {
  delegate bool EP(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr p, EP f, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool i, uint p);
  [DllImport("kernel32.dll")] static extern IntPtr VirtualAllocEx(IntPtr p, IntPtr a, uint s, uint t, uint pr);
  [DllImport("kernel32.dll")] static extern bool WriteProcessMemory(IntPtr p, IntPtr a, byte[] b, uint s, out IntPtr w);
  [DllImport("kernel32.dll")] static extern bool ReadProcessMemory(IntPtr p, IntPtr a, byte[] b, uint s, out IntPtr r);
  static string Cls(IntPtr h){var s=new StringBuilder(256);GetClassName(h,s,256);return s.ToString();}
  static IntPtr proc, buf;
  static string Remote(IntPtr h, uint msg, IntPtr w, byte[] hdr, int textOff, bool ansi){
    IntPtr n; WriteProcessMemory(proc,buf,hdr,(uint)hdr.Length,out n);
    SendMessage(h,msg,w,buf);
    var t=new byte[4096]; ReadProcessMemory(proc,(IntPtr)(buf.ToInt32()+textOff),t,4096,out n);
    string s = ansi ? Encoding.GetEncoding(1252).GetString(t) : Encoding.Unicode.GetString(t);
    int z=s.IndexOf('\0'); return z>=0?s.Substring(0,z):s;
  }
  static void Main(){
    Console.OutputEncoding = new UTF8Encoding(false);
    IntPtr main=IntPtr.Zero;
    EnumWindows((h,l)=>{ if(Cls(h)=="TFMain"){main=h;return false;} return true; },IntPtr.Zero);
    if(main==IntPtr.Zero){Console.WriteLine("NO_MAIN");return;}
    var lists=new List<IntPtr>(); IntPtr sb=IntPtr.Zero;
    EnumChildWindows(main,(h,l)=>{ string c=Cls(h); if(c=="TListView" && Cls(GetParent(h))=="TTabSheet")lists.Add(h); if(c=="TStatusBar")sb=h; return true; },IntPtr.Zero);
    uint pid; GetWindowThreadProcessId(main,out pid);
    proc=OpenProcess(0x1F0FFF,false,pid);
    buf=VirtualAllocEx(proc,IntPtr.Zero,16384,0x3000,0x04);
    if(sb!=IntPtr.Zero){
      int parts=(int)SendMessage(sb,0x0406,IntPtr.Zero,IntPtr.Zero);
      for(int i=0;i<Math.Max(parts,1);i++){ string s=Remote(sb,0x0402/*SB_GETTEXTA*/,(IntPtr)i,new byte[0],0,true); Console.WriteLine("STATUS\t"+s); }
    }
    // the messages list is the TListView on the "Meldungen" tab sheet
    for(int li=0; li<lists.Count; li++){
      IntPtr lv=lists[li];
      int cnt=(int)SendMessage(lv,0x1004,IntPtr.Zero,IntPtr.Zero);
      for(int i=0;i<cnt && i<2000;i++){
        var row=new List<string>();
        for(int sub=0;sub<3;sub++){
          var hdr=new byte[64]; // LVITEMA: mask,iItem,iSubItem,state,stateMask,pszText,cchTextMax,...
          BitConverter.GetBytes(1).CopyTo(hdr,0); BitConverter.GetBytes(i).CopyTo(hdr,4); BitConverter.GetBytes(sub).CopyTo(hdr,8);
          BitConverter.GetBytes(buf.ToInt32()+64).CopyTo(hdr,20); BitConverter.GetBytes(4000).CopyTo(hdr,24);
          row.Add(Remote(lv,0x102D/*LVM_GETITEMTEXTA*/,(IntPtr)i,hdr,64,true));
        }
        Console.WriteLine("ROW\t"+li+"\t"+string.Join("\t",row.ToArray()));
      }
    }
  }
}
