import os, sys, win32com.client
path=os.path.abspath(sys.argv[1]); out=os.path.abspath(sys.argv[2])
os.makedirs(out, exist_ok=True)
power=win32com.client.DispatchEx('PowerPoint.Application')
power.Visible=1
pres=power.Presentations.Open(path, ReadOnly=True, Untitled=False, WithWindow=False)
try:
    pres.Export(out, 'PNG', 1920, 1080)
    print('slides', pres.Slides.Count, 'rendered', out)
finally:
    pres.Close(); power.Quit()
