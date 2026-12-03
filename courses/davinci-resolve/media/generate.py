"""Generate synthetic training media. Requires ffmpeg, ffprobe and espeak on PATH.
Run in a new output directory. No overwrite. No network."""
import subprocess as s
import pathlib, json, hashlib, shutil, sys, tempfile
out = pathlib.Path(sys.argv[1] if len(sys.argv)>1 else 'media')
out.mkdir(parents=True, exist_ok=True)
for tool in ('ffmpeg','ffprobe','espeak'):
    if not shutil.which(tool):
        raise SystemExit('Missing '+tool)
def ff(name,*args):
    s.run(['ffmpeg','-hide_banner','-loglevel','error','-n',*args,str(out/name)],check=True)
for i,(duration,pattern) in enumerate([(15,'testsrc2'),(20,'smptebars'),(10,'testsrc'),(15,'smptehdbars'),(20,'testsrc2')],1):
    ff(f'Video_{i:02}.mp4','-f','lavfi','-i',f'{pattern}=size=1920x1080:rate=25','-f','lavfi','-i',f'sine=frequency={330+i*55}:sample_rate=48000','-t',str(duration),'-c:v','libx264','-preset','ultrafast','-crf','23','-pix_fmt','yuv420p','-threads','2','-c:a','aac','-b:a','128k','-af','volume=0.25','-movflags','+faststart')
ff('Music_01.wav','-f','lavfi','-i','aevalsrc=0.05*sin(2*PI*220*t)+0.04*sin(2*PI*277.18*t)+0.03*sin(2*PI*329.63*t):s=48000','-t','60','-af','afade=t=in:d=2,afade=t=out:st=58:d=2','-c:a','pcm_s16le')
with tempfile.TemporaryDirectory() as td:
    p=pathlib.Path(td)/'voice.wav'
    s.run(['espeak','-v','en','-s','125','-w',str(p),'This is a synthetic voice for video editing practice. Adjust the volume. Listen to the background sound. Practice fading the audio in and out.'],check=True)
    ff('Voice_01.wav','-i',str(p),'-af','apad','-t','30','-ar','48000','-c:a','pcm_s16le')
ff('Image_01.png','-f','lavfi','-i','testsrc2=size=1920x1080','-frames:v','1','-threads','1')
ff('Logo_01.png','-f','lavfi','-i','color=c=navy:s=512x512','-vf','drawbox=x=96:y=96:w=320:h=320:color=white:t=12,drawbox=x=180:y=180:w=152:h=152:color=cyan:t=fill','-frames:v','1','-threads','1')
manifest={}
for p in sorted(out.iterdir()):
    if p.suffix not in ('.mp4','.wav','.png'): continue
    info=json.loads(s.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)]))
    manifest[p.name]={'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size,'duration':info['format'].get('duration'),'streams':[{k:v for k,v in x.items() if k in ('codec_name','codec_type','width','height','r_frame_rate','sample_rate','channels')} for x in info['streams']]}
(out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
