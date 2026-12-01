import os, sys, shutil, subprocess, tkinter as tk
from tkinter import ttk, filedialog, messagebox
APP='Zycraft'; VERSION='1.0.0'
DEFAULT=os.path.join(os.environ.get('LOCALAPPDATA',os.path.expanduser('~')),'Programs',APP)
BG='#0b1018'; PANEL='#121c29'; PANEL2='#19283a'; ACC='#42a5f5'; ACC2='#34d399'; TEXT='#eef5ff'; MUTED='#9aacc2'
def bundled_exe():
    root=getattr(sys,'_MEIPASS',os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root,'Zycraft.exe')
class Installer(tk.Tk):
 def __init__(self):
  super().__init__();self.title('Zycraft Setup');self.set_window_icon();self.geometry('760x520');self.resizable(False,False);self.configure(bg=BG);self.dest=tk.StringVar(value=DEFAULT);self.step=0
  self.style=ttk.Style(self);self.style.theme_use('clam');self.style.configure('Z.Horizontal.TProgressbar',background=ACC,troughcolor='#26384b',borderwidth=0,thickness=12)
  self.header=tk.Frame(self,bg=BG);self.header.pack(fill='x',padx=28,pady=(20,12));self.logo(self.header,52).pack(side='left',padx=(0,12));
  tx=tk.Frame(self.header,bg=BG);tx.pack(side='left',anchor='w');tk.Label(tx,text='ZYCRAFT',font=('Segoe UI',23,'bold'),fg=TEXT,bg=BG).pack(anchor='w');tk.Label(tx,text='MINECRAFT LAUNCHER  •  SETUP',font=('Segoe UI',9,'bold'),fg=ACC,bg=BG).pack(anchor='w')
  tk.Label(self.header,text='VERSION '+VERSION,font=('Segoe UI',9),fg=MUTED,bg=BG).pack(side='right',anchor='s',pady=8)
  tk.Frame(self,bg='#243347',height=1).pack(fill='x',padx=28,pady=(4,16));self.main=tk.Frame(self,bg=PANEL);self.main.pack(fill='both',expand=True,padx=28);self.bottom=tk.Frame(self,bg=BG);self.bottom.pack(fill='x',padx=28,pady=18);self.show()
 def asset_path(self,name):
  root=getattr(sys,'_MEIPASS',os.path.dirname(os.path.abspath(__file__)))
  return os.path.join(root,name)
 def set_window_icon(self):
  try:self.iconbitmap(self.asset_path('zycraft.ico'))
  except Exception:pass
 def logo(self,parent,size):
  try:
   im=tk.PhotoImage(file=self.asset_path('zycraft_logo.png'))
   im=im.subsample(max(1,im.width()//size),max(1,im.height()//size))
   c=tk.Label(parent,image=im,bg=BG);c.image=im;return c
  except Exception:pass
 def logo(self,parent,size):
  c=tk.Canvas(parent,width=size,height=size,bg=BG,highlightthickness=0);c.create_rectangle(3,3,size-3,size-3,fill='#18283c',outline='#31516f',width=2);s=size/64
  # blocky Z mark
  pts=[(13,15),(49,15),(49,24),(24,42),(49,42),(49,50),(13,50),(13,41),(38,23),(13,23)]
  c.create_polygon(*[v for p in pts for v in (p[0]*s,p[1]*s)],fill=ACC,outline='#b7e5ff',width=1.5);c.create_rectangle(8*s,8*s,14*s,14*s,fill=ACC2,outline='');return c
 def clear(self):
  for w in self.main.winfo_children():w.destroy()
  for w in self.bottom.winfo_children():w.destroy()
 def button(self,label,fn,primary=False):return tk.Button(self.bottom,text=label,command=fn,bg=ACC if primary else '#253449',fg='#061321' if primary else TEXT,activebackground='#70bcff',activeforeground='#061321',bd=0,padx=22,pady=11,font=('Segoe UI',10,'bold'),cursor='hand2')
 def artwork(self):
  c=tk.Canvas(self.main,width=210,height=210,bg=PANEL,highlightthickness=0);c.pack(side='right',padx=18,pady=20)
  c.create_rectangle(20,25,180,185,fill='#1d3046',outline='#304c69',width=2)
  # stylized voxel scenery
  for x,y,col in [(28,135,'#315a75'),(62,115,'#276a70'),(96,145,'#3c647e'),(130,100,'#2a536d'),(150,145,'#24445e')]:c.create_rectangle(x,y,x+42,y+42,fill=col,outline='#527c96',width=1)
  c.create_rectangle(45,50,145,150,fill='#142236',outline='#5d93bd',width=2);c.create_polygon(55,70,130,70,130,85,80,125,130,125,130,140,55,140,55,125,105,85,55,85,fill=ACC,outline='#a8ddff');c.create_text(105,165,text='VOXEL  •  GAME',fill=MUTED,font=('Segoe UI',8,'bold'))
  return c
 def show(self):
  self.clear()
  if self.step==0:
   self.artwork();tk.Label(self.main,text='Добро пожаловать в Zycraft',font=('Segoe UI',20,'bold'),fg=TEXT,bg=PANEL).pack(anchor='w',padx=24,pady=(28,15));tk.Label(self.main,text='Установите игровой лаунчер и начните собирать свои\nмиры, версии и игровые профили.',font=('Segoe UI',11),fg=MUTED,bg=PANEL,justify='left').pack(anchor='w',padx=24);tk.Label(self.main,text='◆  Установка в выбранную папку\n◆  Ярлыки рабочего стола и меню Пуск\n◆  Удаление через настройки Windows\n◆  Без дополнительных компонентов',font=('Segoe UI',10),fg=TEXT,bg=PANEL,justify='left').pack(anchor='w',padx=24,pady=22)
   self.button('Отмена',self.destroy).pack(side='right');self.button('Продолжить  ›',self.next,True).pack(side='right',padx=8)
  elif self.step==1:
   tk.Label(self.main,text='Выберите место установки',font=('Segoe UI',18,'bold'),fg=TEXT,bg=PANEL).pack(anchor='w',padx=24,pady=(30,12));tk.Label(self.main,text='Лаунчер будет установлен в выбранную папку.',fg=MUTED,bg=PANEL).pack(anchor='w',padx=24,pady=(0,14));r=tk.Frame(self.main,bg=PANEL);r.pack(fill='x',padx=24);ttk.Entry(r,textvariable=self.dest,font=('Segoe UI',10)).pack(side='left',fill='x',expand=True,ipady=8);tk.Button(r,text='Обзор…',command=self.browse,bg='#253449',fg=TEXT,bd=0,padx=15,pady=9).pack(side='left',padx=9);tk.Label(self.main,text='Рекомендуемый путь: пользовательская папка Programs.',font=('Segoe UI',9),fg=MUTED,bg=PANEL).pack(anchor='w',padx=24,pady=14)
   self.button('Назад',self.back).pack(side='right');self.button('Установить',self.install,True).pack(side='right',padx=8)
  elif self.step==2:
   tk.Label(self.main,text='Установка Zycraft',font=('Segoe UI',19,'bold'),fg=TEXT,bg=PANEL).pack(anchor='w',padx=24,pady=(35,16));self.status=tk.Label(self.main,text='Подготовка…',font=('Segoe UI',11),fg=MUTED,bg=PANEL);self.status.pack(anchor='w',padx=24,pady=(0,15));self.bar=ttk.Progressbar(self.main,style='Z.Horizontal.TProgressbar',mode='determinate',maximum=100);self.bar.pack(fill='x',padx=24);self.percent=tk.Label(self.main,text='0%',font=('Segoe UI',10,'bold'),fg=ACC,bg=PANEL);self.percent.pack(anchor='e',padx=24,pady=9);self.tasks=tk.Label(self.main,text='• Подготовка файлов\n• Копирование лаунчера\n• Создание ярлыков\n• Регистрация деинсталляции',font=('Segoe UI',10),fg=MUTED,bg=PANEL,justify='left');self.tasks.pack(anchor='w',padx=24,pady=10)
  else:
   tk.Label(self.main,text='✓  Zycraft установлен!',font=('Segoe UI',21,'bold'),fg=ACC2,bg=PANEL).pack(anchor='w',padx=24,pady=(35,15));tk.Label(self.main,text='Установка завершена. Лаунчер готов к запуску.',font=('Segoe UI',11),fg=TEXT,bg=PANEL).pack(anchor='w',padx=24);tk.Label(self.main,text='Папка:\n'+self.dest.get(),font=('Segoe UI',10),fg=MUTED,bg=PANEL,justify='left').pack(anchor='w',padx=24,pady=16);self.run=tk.BooleanVar(value=True);tk.Checkbutton(self.main,text='Запустить Zycraft сейчас',variable=self.run,fg=TEXT,bg=PANEL,selectcolor=BG,activebackground=PANEL).pack(anchor='w',padx=24,pady=8);self.button('Готово',self.finish,True).pack(side='right')
 def next(self):self.step=1;self.show()
 def back(self):self.step=0;self.show()
 def browse(self):d=filedialog.askdirectory(initialdir=self.dest.get());self.dest.set(d) if d else None
 def install(self):
  src=bundled_exe();dest=self.dest.get().strip()
  if not os.path.isfile(src):messagebox.showerror('Ошибка','В пакете установки отсутствует Zycraft.exe.');return
  if not dest:messagebox.showerror('Ошибка','Укажите папку установки.');return
  self.step=2;self.show();self.update_idletasks()
  try:self.install_files(src,dest)
  except Exception as e:messagebox.showerror('Ошибка установки',str(e));self.step=1;self.show();return
  self.step=3;self.show()
 def install_files(self,src,dest):
  os.makedirs(dest,exist_ok=True);exe=os.path.join(dest,'Zycraft.exe');shutil.copy2(src,exe);self.progress(25,'Копирование лаунчера…')
  # Resolve the actual Desktop location (including OneDrive redirection) via Windows shell.
  desktop=subprocess.check_output(['powershell','-NoProfile','-Command','[Environment]::GetFolderPath("Desktop")'],text=True,timeout=30).strip()
  start=os.path.join(os.environ.get('APPDATA',''),'Microsoft','Windows','Start Menu','Programs','Zycraft');os.makedirs(start, exist_ok=True)
  def ps_quote(value): return "'" + str(value).replace("'", "''") + "'"
  def shortcut(path):
   ps='$w=New-Object -ComObject WScript.Shell;$s=$w.CreateShortcut('+ps_quote(path)+');$s.TargetPath='+ps_quote(exe)+';$s.WorkingDirectory='+ps_quote(dest)+';$s.IconLocation='+ps_quote(os.path.join(dest,'Zycraft.exe'))+';$s.Save()'
   # Use EncodedCommand to avoid cmd/PowerShell quote and backslash parsing problems.
   encoded=__import__('base64').b64encode(ps.encode('utf-16le')).decode('ascii')
   result=subprocess.run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand',encoded],capture_output=True,text=True,timeout=30)
   if result.returncode: raise RuntimeError('Не удалось создать ярлык: '+(result.stderr or result.stdout or 'PowerShell error'))
  shortcut(os.path.join(desktop,'Zycraft.lnk'));shortcut(os.path.join(start,'Zycraft.lnk'));self.progress(55,'Создание ярлыков…')
  uninstaller=os.path.join(dest,'uninstall.bat');startfolder=start;deskshortcut=os.path.join(desktop,'Zycraft.lnk')
  bat='''@echo off\nsetlocal\nreg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Zycraft" /f >nul 2>&1\ndel "{desk}" >nul 2>&1\nrmdir "{start}" >nul 2>&1\necho Removing Zycraft files...\ntimeout /t 2 /nobreak >nul\ndel "{exe}" >nul 2>&1\ndel "%~f0" >nul 2>&1\nrmdir "{dest}" >nul 2>&1\n'''.format(desk=deskshortcut,start=startfolder,exe=exe,dest=dest)
  with open(uninstaller,'w',encoding='utf-8') as f:f.write(bat)
  # Register uninstall information using Python's native Windows registry API, not PowerShell.
  try:
   import winreg
   key_path=r'Software\Microsoft\Windows\CurrentVersion\Uninstall\Zycraft'
   with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,key_path,0,winreg.KEY_WRITE) as regkey:
    winreg.SetValueEx(regkey,'DisplayName',0,winreg.REG_SZ,'Zycraft')
    winreg.SetValueEx(regkey,'DisplayVersion',0,winreg.REG_SZ,VERSION)
    winreg.SetValueEx(regkey,'Publisher',0,winreg.REG_SZ,'Zycraft')
    winreg.SetValueEx(regkey,'InstallLocation',0,winreg.REG_SZ,dest)
    winreg.SetValueEx(regkey,'DisplayIcon',0,winreg.REG_SZ,exe)
    winreg.SetValueEx(regkey,'UninstallString',0,winreg.REG_SZ,'\\"'+uninstaller+'\\"')
    winreg.SetValueEx(regkey,'NoModify',0,winreg.REG_DWORD,1)
    winreg.SetValueEx(regkey,'NoRepair',0,winreg.REG_DWORD,1)
  except Exception as e:
   raise RuntimeError('Не удалось зарегистрировать удаление в реестре Windows: '+str(e))
  self.progress(85,'Регистрация в Windows…');self.progress(100,'Установка завершена')
 def progress(self,value,msg):self.status.config(text=msg);self.bar['value']=value;self.percent.config(text=f'{value}%');self.update_idletasks()
 def finish(self):
  if self.run.get():
   try:subprocess.Popen([os.path.join(self.dest.get(),'Zycraft.exe')],cwd=self.dest.get())
   except Exception as e:messagebox.showerror('Ошибка запуска',str(e))
  self.destroy()
Installer().mainloop()
