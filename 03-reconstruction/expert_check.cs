// Reads HS Experte's window state for expert_env.py (wine-mono's C# compiler builds it):
//   expert_check.exe        check result: status bar ("Gefundene Fehler: n") and the "Meldungen" list view rows
//   expert_check.exe tabs   tabs of the "Projekt übertragen" dialog: index, selected, text, screen rectangle
//   expert_check.exe controls          child controls of that dialog: class, text, visible, enabled, rectangle
//   expert_check.exe selecttab PREFIX  select the tab whose text starts with PREFIX (no mouse)
//   expert_check.exe setfile PATH      set the file name: the visible, enabled edit of the shown tab sheet
//   expert_check.exe press CAPTION     press the dialog's button or radio button with that caption (BM_CLICK, no mouse)
//   expert_check.exe menu [PATH]       list the main window's menu, or run the item PATH ("HomeServer/Übertragen")
//   expert_check.exe messages          the dialog's "Meldungen" list, one line per entry
//   expert_check.exe toolbar [CAPTION] list the main toolbar's buttons, or press the one with that caption
//   expert_check.exe boxes             visible message boxes: title, text, buttons
//   expert_check.exe boxpress TITLE CAPTION   press a button of the message box with that title
//   expert_check.exe savedialog PATH   in an open file dialog (#32770): file name set, "Save"/"Open" pressed
// Window messages, not screen coordinates: a moved or covered window does not change what is done.
using System; using System.Text; using System.Runtime.InteropServices; using System.Collections.Generic;
class C {
  delegate bool EP(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr p, EP f, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  // Every message to Expert's windows goes through SendMessageTimeout: a window that is busy (loading a project,
  // compiling) or hung must never block this tool. 3 s per message; SMTO_ABORTIFHUNG | SMTO_BLOCK.
  const uint SMTO=0x0003, SMTO_MS=3000;
  [DllImport("user32.dll", EntryPoint="SendMessageTimeoutW")] static extern IntPtr SMT(IntPtr h, uint m, IntPtr w, IntPtr l, uint f, uint t, out IntPtr r);
  [DllImport("user32.dll", EntryPoint="SendMessageTimeoutW", CharSet=CharSet.Unicode)] static extern IntPtr SMT(IntPtr h, uint m, IntPtr w, string l, uint f, uint t, out IntPtr r);
  [DllImport("user32.dll", EntryPoint="SendMessageTimeoutW", CharSet=CharSet.Unicode)] static extern IntPtr SMT(IntPtr h, uint m, IntPtr w, StringBuilder l, uint f, uint t, out IntPtr r);
  static IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l){ IntPtr r; SMT(h,m,w,l,SMTO,SMTO_MS,out r); return r; }
  static IntPtr SendMessage(IntPtr h, uint m, IntPtr w, string l){ IntPtr r; SMT(h,m,w,l,SMTO,SMTO_MS,out r); return r; }
  static IntPtr SendMessage(IntPtr h, uint m, IntPtr w, StringBuilder l){ IntPtr r; SMT(h,m,w,l,SMTO,SMTO_MS,out r); return r; }
  [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern IntPtr GetMenu(IntPtr h);
  [DllImport("user32.dll")] static extern int GetMenuItemCount(IntPtr m);
  [DllImport("user32.dll")] static extern IntPtr GetSubMenu(IntPtr m, int i);
  [DllImport("user32.dll")] static extern uint GetMenuItemID(IntPtr m, int i);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetMenuString(IntPtr m, uint i, StringBuilder s, int n, uint f);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);
  [DllImport("user32.dll")] static extern int GetDlgCtrlID(IntPtr h);
  [StructLayout(LayoutKind.Sequential)] struct RC { public int l, t, r, b; }
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RC r);
  [StructLayout(LayoutKind.Sequential)] struct PT { public int x, y; }
  [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr h, ref PT p);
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
  static IntPtr Dialog(){
    IntPtr dlg=IntPtr.Zero;
    EnumWindows((h,l)=>{ var t=new StringBuilder(256); GetWindowText(h,t,256); if(t.ToString().StartsWith("Projekt ")&&t.ToString().Contains("bertragen")&&IsWindowVisible(h)){dlg=h;return false;} return true; },IntPtr.Zero);
    return dlg;
  }
  static string Text(IntPtr h){ var t=new StringBuilder(1024); SendMessage(h,0x000D/*WM_GETTEXT*/,(IntPtr)1024,t); return t.ToString(); }
  static List<IntPtr> Children(IntPtr p){ var o=new List<IntPtr>(); EnumChildWindows(p,(h,l)=>{o.Add(h);return true;},IntPtr.Zero); return o; }
  static bool Shown(IntPtr h, IntPtr top){ for(IntPtr x=h; x!=IntPtr.Zero && x!=top; x=GetParent(x)) if(!IsWindowVisible(x)) return false; return true; }
  static void Controls(){
    IntPtr dlg=Dialog(); if(dlg==IntPtr.Zero){Console.WriteLine("NO_DIALOG");return;}
    foreach(var h in Children(dlg)){ RC r; GetWindowRect(h,out r);
      Console.WriteLine("CTL\t"+Cls(h)+"\t"+Text(h).Replace("\t"," ")+"\t"+(Shown(h,dlg)?1:0)+"\t"+(IsWindowEnabled(h)?1:0)+"\t"+r.l+"\t"+r.t+"\t"+(r.r-r.l)+"\t"+(r.b-r.t)
        +((Cls(h)=="TRadioButton"||Cls(h)=="TCheckBox")?"\t"+(int)SendMessage(h,0x00F0/*BM_GETCHECK*/,IntPtr.Zero,IntPtr.Zero):"")); }
  }
  static int SelectTab(string prefix){
    IntPtr dlg=Dialog(); if(dlg==IntPtr.Zero){Console.WriteLine("NO_DIALOG");return 1;}
    IntPtr tc=IntPtr.Zero; foreach(var h in Children(dlg)) if(Cls(h)=="TPageControl"){tc=h;break;}
    if(tc==IntPtr.Zero){Console.WriteLine("NO_TABS");return 1;}
    uint pid; GetWindowThreadProcessId(dlg,out pid); proc=OpenProcess(0x1F0FFF,false,pid); buf=VirtualAllocEx(proc,IntPtr.Zero,16384,0x3000,0x04);
    int n=(int)SendMessage(tc,0x1304,IntPtr.Zero,IntPtr.Zero);
    for(int i=0;i<n;i++){
      var hdr=new byte[64]; BitConverter.GetBytes(1).CopyTo(hdr,0); BitConverter.GetBytes(buf.ToInt32()+64).CopyTo(hdr,12); BitConverter.GetBytes(256).CopyTo(hdr,16);
      string text=Remote(tc,0x1305,(IntPtr)i,hdr,64,true).Replace("&","");
      if(!text.StartsWith(prefix)) continue;
      // The page control changes its page on mouse messages; TCM_SETCURSEL only moves the tab index (the page
      // shown stays). The click goes to the tab control window in its own client coordinates, not to the screen.
      IntPtr nb; var rect=new byte[16]; WriteProcessMemory(proc,buf,rect,16,out nb);
      SendMessage(tc,0x130A/*TCM_GETITEMRECT*/,(IntPtr)i,buf); ReadProcessMemory(proc,buf,rect,16,out nb);
      int l0=BitConverter.ToInt32(rect,0), r0=BitConverter.ToInt32(rect,8);
      if(r0-l0<4){Console.WriteLine("TAB_HIDDEN\t"+text);return 1;}
      int cx=(l0+r0)/2, cy=(BitConverter.ToInt32(rect,4)+BitConverter.ToInt32(rect,12))/2;
      IntPtr lp=(IntPtr)((cy<<16)|(cx&0xFFFF));
      SendMessage(tc,0x0201/*WM_LBUTTONDOWN*/,(IntPtr)1,lp); SendMessage(tc,0x0202/*WM_LBUTTONUP*/,IntPtr.Zero,lp);
      // selected = the tab sheet with this caption is the one shown
      bool shown=false; foreach(var h in Children(dlg)) if(Cls(h)=="TTabSheet" && Text(h).Replace("&","")==text && IsWindowVisible(h)) shown=true;
      Console.WriteLine(shown?"SELECTED\t"+text:"NOT_SELECTED\t"+text); return shown?0:1;
    }
    Console.WriteLine("NO_SUCH_TAB"); return 1;
  }
  static int SetFile(string path){
    IntPtr dlg=Dialog(); if(dlg==IntPtr.Zero){Console.WriteLine("NO_DIALOG");return 1;}
    var edits=new List<IntPtr>();
    foreach(var h in Children(dlg)) if(Cls(h)=="TEdit" && Shown(h,dlg) && IsWindowEnabled(h)) edits.Add(h);
    if(edits.Count!=1){Console.WriteLine("EDITS\t"+edits.Count);return 1;}
    SendMessage(edits[0],0x000C/*WM_SETTEXT*/,IntPtr.Zero,path);
    string back=Text(edits[0]); Console.WriteLine((back==path?"SET\t":"MISMATCH\t")+back); return back==path?0:1;
  }
  static int Press(IntPtr top, string caption){
    foreach(var h in Children(top)){
      string c=Cls(h); if((c=="TButton"||c=="Button"||c=="TBitBtn"||c=="TRadioButton") && Text(h).Replace("&","")==caption && Shown(h,top) && IsWindowEnabled(h)){
        // posted, not sent: Expert runs a whole transfer inside the button's handler, and a sent message would
        // wait for it to finish
        PostMessage(h,0x00F5/*BM_CLICK*/,IntPtr.Zero,IntPtr.Zero); Console.WriteLine("PRESSED\t"+caption); return 0; }
    }
    Console.WriteLine("NO_BUTTON\t"+caption); return 1;
  }
  static int SaveDialog(string path){
    IntPtr fd=IntPtr.Zero;
    EnumWindows((h,l)=>{ if(Cls(h)=="#32770"&&IsWindowVisible(h)){fd=h;return false;} return true; },IntPtr.Zero);
    if(fd==IntPtr.Zero){Console.WriteLine("NO_FILE_DIALOG");return 1;}
    IntPtr edit=IntPtr.Zero;
    foreach(var h in Children(fd)){ string c=Cls(h); if((c=="Edit") && IsWindowVisible(h)){edit=h;break;} }
    if(edit==IntPtr.Zero){Console.WriteLine("NO_EDIT");return 1;}
    SendMessage(edit,0x000C,IntPtr.Zero,path);
    if(Text(edit)!=path){Console.WriteLine("MISMATCH\t"+Text(edit));return 1;}
    foreach(var cap in new[]{"Save","Speichern","Open","Öffnen"}) if(Press(fd,cap)==0) return 0;
    return 1;
  }
  static IntPtr Main(){ IntPtr m=IntPtr.Zero; EnumWindows((h,l)=>{ if(Cls(h)=="TFMain"){m=h;return false;} return true; },IntPtr.Zero); return m; }
  static string MenuText(IntPtr m,int i){ var t=new StringBuilder(256); GetMenuString(m,(uint)i,t,256,0x400/*MF_BYPOSITION*/); return t.ToString().Replace("&","").Split('\t')[0]; }
  static void ListMenu(IntPtr m,string pre){ int n=GetMenuItemCount(m); for(int i=0;i<n;i++){ string t=MenuText(m,i); IntPtr sub=GetSubMenu(m,i);
      Console.WriteLine("MENU\t"+pre+t+"\t"+(sub==IntPtr.Zero?GetMenuItemID(m,i).ToString():"-")); if(sub!=IntPtr.Zero) ListMenu(sub,pre+t+"/"); } }
  static int RunMenu(string path){
    IntPtr main=Main(); if(main==IntPtr.Zero){Console.WriteLine("NO_MAIN");return 1;}
    IntPtr m=GetMenu(main); var parts=path.Split('/');
    for(int k=0;k<parts.Length;k++){
      int n=GetMenuItemCount(m), hit=-1;
      for(int i=0;i<n;i++) if(MenuText(m,i)==parts[k]){hit=i;break;}
      if(hit<0){Console.WriteLine("NO_ITEM\t"+parts[k]);return 1;}
      if(k==parts.Length-1){ uint id=GetMenuItemID(m,hit); if(id==0xFFFFFFFF){Console.WriteLine("SUBMENU\t"+path);return 1;}
        PostMessage(main,0x0111/*WM_COMMAND*/,(IntPtr)id,IntPtr.Zero); Console.WriteLine("POSTED\t"+path+"\t"+id); return 0; }
      m=GetSubMenu(m,hit);
    }
    return 1;
  }
  static int Toolbar(string caption){
    IntPtr main=Main(); if(main==IntPtr.Zero){Console.WriteLine("NO_MAIN");return 1;}
    IntPtr tb=IntPtr.Zero; foreach(var h in Children(main)) if(Cls(h)=="TToolBar"){tb=h;break;}
    if(tb==IntPtr.Zero){Console.WriteLine("NO_TOOLBAR");return 1;}
    uint pid; GetWindowThreadProcessId(main,out pid); proc=OpenProcess(0x1F0FFF,false,pid); buf=VirtualAllocEx(proc,IntPtr.Zero,16384,0x3000,0x04);
    int n=(int)SendMessage(tb,0x0418/*TB_BUTTONCOUNT*/,IntPtr.Zero,IntPtr.Zero);
    for(int i=0;i<n;i++){
      IntPtr nb; var b=new byte[20]; WriteProcessMemory(proc,buf,b,20,out nb);
      SendMessage(tb,0x0417/*TB_GETBUTTON*/,(IntPtr)i,buf); ReadProcessMemory(proc,buf,b,20,out nb);
      int id=BitConverter.ToInt32(b,4); byte state=b[8];
      string text=Remote(tb,0x042D/*TB_GETBUTTONTEXTA*/,(IntPtr)id,new byte[0],0,true).Replace("&","");
      if(caption==null){ Console.WriteLine("BUTTON\t"+i+"\t"+id+"\t"+state+"\t"+text); continue; }
      if(text==caption){
        if((state&4)==0){Console.WriteLine("DISABLED\t"+caption);return 1;}
        // A Delphi tool button acts on mouse messages, not on WM_COMMAND: they are sent to the toolbar window at
        // the button's centre in the toolbar's own client coordinates (not a screen click).
        var r=new byte[16]; WriteProcessMemory(proc,buf,r,16,out nb);
        SendMessage(tb,0x041D/*TB_GETITEMRECT*/,(IntPtr)i,buf); ReadProcessMemory(proc,buf,r,16,out nb);
        int cx=(BitConverter.ToInt32(r,0)+BitConverter.ToInt32(r,8))/2, cy=(BitConverter.ToInt32(r,4)+BitConverter.ToInt32(r,12))/2;
        IntPtr lp=(IntPtr)((cy<<16)|(cx&0xFFFF));
        PostMessage(tb,0x0201/*WM_LBUTTONDOWN*/,(IntPtr)1,lp); PostMessage(tb,0x0202/*WM_LBUTTONUP*/,IntPtr.Zero,lp);
        Console.WriteLine("PRESSED\t"+caption+"\t"+id); return 0; }
    }
    if(caption!=null){Console.WriteLine("NO_BUTTON\t"+caption);return 1;}
    return 0;
  }
  static int Messages(){
    IntPtr dlg=Dialog(); if(dlg==IntPtr.Zero){Console.WriteLine("NO_DIALOG");return 1;}
    foreach(var h in Children(dlg)) if(Cls(h)=="TListBox"){
      int n=(int)SendMessage(h,0x018B/*LB_GETCOUNT*/,IntPtr.Zero,IntPtr.Zero);
      Console.WriteLine("COUNT\t"+n);
      for(int i=0;i<n;i++){ var t=new StringBuilder(2048); SendMessage(h,0x0189/*LB_GETTEXT*/,(IntPtr)i,t); Console.WriteLine("MSG\t"+t.ToString().Replace("\t"," ")); }
      return 0; }
    // Expert 4.13: a TListView with the columns time and message
    foreach(var h in Children(dlg)) if(Cls(h)=="TListView"){
      uint pid; GetWindowThreadProcessId(dlg,out pid); proc=OpenProcess(0x1F0FFF,false,pid); buf=VirtualAllocEx(proc,IntPtr.Zero,16384,0x3000,0x04);
      int n=(int)SendMessage(h,0x1004/*LVM_GETITEMCOUNT*/,IntPtr.Zero,IntPtr.Zero);
      Console.WriteLine("COUNT\t"+n);
      for(int i=0;i<n && i<2000;i++){
        var row=new List<string>();
        for(int sub=0;sub<2;sub++){
          var hdr=new byte[64];
          BitConverter.GetBytes(1).CopyTo(hdr,0); BitConverter.GetBytes(i).CopyTo(hdr,4); BitConverter.GetBytes(sub).CopyTo(hdr,8);
          BitConverter.GetBytes(buf.ToInt32()+64).CopyTo(hdr,20); BitConverter.GetBytes(4000).CopyTo(hdr,24);
          row.Add(Remote(h,0x102D/*LVM_GETITEMTEXTA*/,(IntPtr)i,hdr,64,true));
        }
        Console.WriteLine("MSG\t"+string.Join(" ",row.ToArray()).Replace("\t"," "));
      }
      return 0; }
    Console.WriteLine("NO_LIST"); return 1;
  }
  static List<IntPtr> Boxes(){
    var o=new List<IntPtr>();
    // message boxes only: a file dialog (#32770 with an edit or combo box) is not one
    // Expert's own boxes are Delphi forms (TMessageForm, TFWarnung "Achtung", ...): every visible top-level form
    // except the main window, the transfer dialog and the application window counts
    var skip=new HashSet<string>{"TFMain","TFTransfer","TApplication"};
    EnumWindows((h,l)=>{ string c=Cls(h); if((c=="#32770"||(c.StartsWith("T")&&!skip.Contains(c)))&&IsWindowVisible(h)){
      bool file=false; foreach(var k in Children(h)){ string kc=Cls(k); if(kc=="Edit"||kc=="ComboBox"||kc=="ComboBoxEx32") file=true; }
      // a box has at least one button; a form without one (splash, progress window) is not a box
      bool button=false; foreach(var k in Children(h)){ string kc=Cls(k); if(kc=="TButton"||kc=="Button"||kc=="TBitBtn") button=true; }
      if(!file && button) o.Add(h); } return true; },IntPtr.Zero);
    return o;
  }
  static void ListBoxes(){
    foreach(var b in Boxes()){
      var t=new StringBuilder(256); GetWindowText(b,t,256); var texts=new List<string>(); var buttons=new List<string>();
      foreach(var h in Children(b)){ string c=Cls(h); string x=Text(h).Replace("\t"," ").Replace("\r"," ").Replace("\n"," ");
        if(c=="TButton"||c=="Button"||c=="TBitBtn") buttons.Add(x.Replace("&","")); else if(x.Length>0 && c!="TCheckBox") texts.Add(x.Length>160?x.Substring(0,160):x); }
      Console.WriteLine("BOX\t"+Cls(b)+"\t"+t+"\t"+string.Join(" | ",texts.ToArray())+"\t"+string.Join(",",buttons.ToArray()));
    }
  }
  static int BoxPress(string title,string caption){
    foreach(var b in Boxes()){ var t=new StringBuilder(256); GetWindowText(b,t,256); if(t.ToString()==title) return Press(b,caption); }
    Console.WriteLine("NO_BOX\t"+title); return 1;
  }
  static void Tabs(){
    IntPtr dlg=IntPtr.Zero;
    EnumWindows((h,l)=>{ var t=new StringBuilder(256); GetWindowText(h,t,256); if(t.ToString().StartsWith("Projekt ")&&t.ToString().Contains("bertragen")){dlg=h;return false;} return true; },IntPtr.Zero);
    if(dlg==IntPtr.Zero){Console.WriteLine("NO_DIALOG");return;}
    IntPtr tc=IntPtr.Zero;
    EnumChildWindows(dlg,(h,l)=>{ if(Cls(h)=="TPageControl"&&tc==IntPtr.Zero)tc=h; return true; },IntPtr.Zero);
    if(tc==IntPtr.Zero){Console.WriteLine("NO_TABS");return;}
    uint pid; GetWindowThreadProcessId(dlg,out pid);
    proc=OpenProcess(0x1F0FFF,false,pid);
    buf=VirtualAllocEx(proc,IntPtr.Zero,16384,0x3000,0x04);
    int n=(int)SendMessage(tc,0x1304/*TCM_GETITEMCOUNT*/,IntPtr.Zero,IntPtr.Zero);
    int sel=(int)SendMessage(tc,0x130B/*TCM_GETCURSEL*/,IntPtr.Zero,IntPtr.Zero);
    for(int i=0;i<n;i++){
      var hdr=new byte[64]; // TCITEMA: mask,dwState,dwStateMask,pszText,cchTextMax,iImage,lParam
      BitConverter.GetBytes(1).CopyTo(hdr,0); BitConverter.GetBytes(buf.ToInt32()+64).CopyTo(hdr,12); BitConverter.GetBytes(256).CopyTo(hdr,16);
      string text=Remote(tc,0x1305/*TCM_GETITEMA*/,(IntPtr)i,hdr,64,true);
      IntPtr nb; var rect=new byte[16]; WriteProcessMemory(proc,buf,rect,16,out nb);
      SendMessage(tc,0x130A/*TCM_GETITEMRECT*/,(IntPtr)i,buf);
      ReadProcessMemory(proc,buf,rect,16,out nb);
      var p=new PT{x=BitConverter.ToInt32(rect,0),y=BitConverter.ToInt32(rect,4)}; ClientToScreen(tc,ref p);
      int w=BitConverter.ToInt32(rect,8)-BitConverter.ToInt32(rect,0), hgt=BitConverter.ToInt32(rect,12)-BitConverter.ToInt32(rect,4);
      Console.WriteLine("TAB\t"+i+"\t"+(i==sel?1:0)+"\t"+text+"\t"+p.x+"\t"+p.y+"\t"+w+"\t"+hgt);
    }
  }
  static void Main(string[] args){
    Console.OutputEncoding = new UTF8Encoding(false);
    if(args.Length>0 && args[0]=="tabs"){ Tabs(); return; }
    if(args.Length>0 && args[0]=="controls"){ Controls(); return; }
    if(args.Length>1 && args[0]=="selecttab"){ Environment.Exit(SelectTab(args[1])); }
    if(args.Length>1 && args[0]=="setfile"){ Environment.Exit(SetFile(args[1])); }
    if(args.Length>1 && args[0]=="press"){ IntPtr d=Dialog(); if(d==IntPtr.Zero){Console.WriteLine("NO_DIALOG");Environment.Exit(1);} Environment.Exit(Press(d,args[1])); }
    if(args.Length>0 && args[0]=="menu"){ if(args.Length>1) Environment.Exit(RunMenu(args[1])); IntPtr mm=Main(); if(mm==IntPtr.Zero){Console.WriteLine("NO_MAIN");return;} ListMenu(GetMenu(mm),""); return; }
    if(args.Length>0 && args[0]=="maincontrols"){ IntPtr mm=Main(); foreach(var h in Children(mm)){ RC r; GetWindowRect(h,out r); if(r.t<120) Console.WriteLine("CTL\t"+Cls(h)+"\t"+Text(h)+"\t"+r.l+"\t"+r.t+"\t"+(r.r-r.l)+"\t"+(r.b-r.t)); } return; }
    if(args.Length>0 && args[0]=="toolbar"){ Environment.Exit(Toolbar(args.Length>1?args[1]:null)); }
    if(args.Length>0 && args[0]=="messages"){ Environment.Exit(Messages()); }
    if(args.Length>0 && args[0]=="windows"){ EnumWindows((h,l)=>{ if(IsWindowVisible(h)){ var t=new StringBuilder(256); GetWindowText(h,t,256);
        Console.WriteLine("WIN\t"+Cls(h)+"\t"+t); foreach(var k in Children(h)) if(t.ToString()=="Achtung") Console.WriteLine("  CHILD\t"+Cls(k)+"\t"+Text(k)); } return true; },IntPtr.Zero); return; }
    if(args.Length>0 && args[0]=="boxes"){ ListBoxes(); return; }
    if(args.Length>2 && args[0]=="boxpress"){ Environment.Exit(BoxPress(args[1],args[2])); }
    if(args.Length>1 && args[0]=="savedialog"){ Environment.Exit(SaveDialog(args[1])); }
    IntPtr main=IntPtr.Zero;
    EnumWindows((h,l)=>{ if(Cls(h)=="TFMain"){main=h;return false;} return true; },IntPtr.Zero);
    if(main==IntPtr.Zero){Console.WriteLine("NO_MAIN");return;}
    var lists=new List<IntPtr>(); IntPtr sb=IntPtr.Zero;
    var anyLists=new List<IntPtr>();
    EnumChildWindows(main,(h,l)=>{ string c=Cls(h); if(c=="TListView"){ if(Cls(GetParent(h))=="TTabSheet")lists.Add(h); else if(IsWindowVisible(h))anyLists.Add(h); } if(c=="TStatusBar")sb=h; return true; },IntPtr.Zero);
    if(lists.Count==0) lists=anyLists;   // Expert 4.13: the messages list sits below the page, not on a tab sheet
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
        var ih=new byte[64]; // LVIF_IMAGE: the row's icon (error, warning, note)
        BitConverter.GetBytes(2).CopyTo(ih,0); BitConverter.GetBytes(i).CopyTo(ih,4);
        Remote(lv,0x1005/*LVM_GETITEMA*/,IntPtr.Zero,ih,64,false);
        var back=new byte[64]; IntPtr rd; ReadProcessMemory(proc,buf,back,64,out rd);
        row.Add("IMG"+BitConverter.ToInt32(back,28));
        Console.WriteLine("ROW\t"+li+"\t"+string.Join("\t",row.ToArray()));
      }
    }
  }
}
