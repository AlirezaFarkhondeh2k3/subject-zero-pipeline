"""CPU media preparation, export and decoded master measurements."""
import json
import math
import re
import subprocess
import wave

from v4_cache import save


def command(args, cwd=None, timeout=1800):
    result = subprocess.run(list(map(str, args)), cwd=cwd, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr[-3000:].decode(errors='replace'))
    return result


def ff(*args, cwd=None):
    return command(['ffmpeg','-nostdin','-hide_banner','-v','error','-xerror','-y',
                    '-threads','1','-filter_threads','1','-filter_complex_threads','1',*args], cwd)


def info(path):
    return json.loads(command(['ffprobe','-v','error','-show_streams','-show_format','-of','json',path]).stdout)


def validate(path, kind):
    data = info(path)
    if not any(s['codec_type'] == kind for s in data['streams']):
        raise ValueError(f'Missing {kind} in {path}')
    duration = float(data['format']['duration'])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f'Invalid duration in {path}')
    ff('-i',path,'-map','0:'+kind[0]+':0','-f','null','-')
    return duration


def samples(path):
    with wave.open(str(path), 'rb') as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (24000, 1, 2):
            raise ValueError(f'Expected 24 kHz mono PCM16: {path}')
        n = wav.getnframes()
        if not n or len(wav.readframes(n)) != 2*n:
            raise ValueError(f'Incomplete WAV: {path}')
        return n


def measure(path):
    result = command(['ffmpeg','-nostdin','-hide_banner','-nostats','-threads','1','-i',path,'-vn',
                      '-af','loudnorm=print_format=json','-f','null','-'])
    record = json.loads(re.findall(rb'\{[^{}]*"input_i"[^{}]*\}', result.stderr)[-1])
    values = dict(lufs=float(record['input_i']), dbtp=float(record['input_tp']))
    if not all(map(math.isfinite, values.values())):
        raise ValueError(f'No measurable program loudness in {path}')
    return values


TONES = {'click': (1800, .045), 'thump': (68, .22), 'chime': (880, .45)}


def sound_events(scene):
    events = scene.get('sound_effects', [])
    if not isinstance(events, list):
        raise ValueError('sound_effects must be a list.')
    for event in events:
        if not isinstance(event, dict) or event.get('type') not in tuple(TONES):
            raise ValueError('Sound effect type must be click, thump or chime.')
        at = event.get('at')
        if type(at) not in (int, float) or not math.isfinite(at) or at < 0:
            raise ValueError('Sound effect at must be a finite, non-negative time in seconds.')
    return events


def effect_samples(events, frames):
    import numpy as np
    stem = np.zeros(frames, dtype=np.float32)
    for event in events:
        start = round(event['at'] * 24000)
        if start >= frames:
            raise ValueError(f"Sound effect outside scene at {event['at']}s.")
        freq, length = TONES[event['type']]
        size = min(round(length * 24000), frames-start)
        t = np.arange(size) / 24000
        envelope = np.minimum(1, t/.003) * np.minimum(1, (size-1-np.arange(size))/72)
        stem[start:start+size] += .09 * envelope * np.exp(-5*t/length) * np.sin(2*np.pi*freq*t)
    return (np.clip(stem, -.12, .12)*32767).astype('<i2').tobytes()


def write_effects(path, voices, effects):
    with wave.open(str(path), 'wb') as stem:
        stem.setparams((1,2,24000,0,'NONE',''))
        for voice, events in zip(voices, effects, strict=True):
            stem.writeframes(effect_samples(events, samples(voice)+4800))


def assemble(folder, voices, clips, music, ass, target, peak, effects=(), *, effects_stem=None):
    import shutil
    shutil.copyfile(ass, folder/'captions.ass')
    count = 0
    lines = []
    with wave.open(str(folder/'voice.wav'), 'wb') as total:
        total.setparams((1,2,24000,0,'NONE',''))
        for i, (voice, clip) in enumerate(zip(voices, clips)):
            n = samples(voice)
            with wave.open(str(voice),'rb') as stem:
                total.writeframes(stem.readframes(n) + bytes(4800*2))
            first = round(count/800)
            count += n+4800
            frames = round(count/800)-first
            duration = float(info(clip)['format']['duration'])
            vf = (f'setpts={frames/(30*duration):.10f}*PTS,fps=30,'
                  'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,'
                  f'tpad=stop_mode=clone:stop_duration=1,setpts=PTS+{first},ass=captions.ass,setpts=PTS-STARTPTS')
            name = f'edit_{i:02}.mp4'
            ff('-i',clip,'-an','-vf',vf,'-frames:v',frames,'-c:v','libx264','-threads','2',
               '-preset','veryfast','-crf','18','-pix_fmt','yuv420p',name,cwd=folder)
            lines.append("file '"+name+"'")
            lines.append(f'duration {frames/30:.9f}')
    (folder/'concat.txt').write_text('\n'.join(lines)+'\n',encoding='ascii')
    effects_input = []
    background = '[m]'
    if any(effects) or effects_stem is not None:
        if effects_stem is None:
            write_effects(folder/'effects.wav', voices, effects)
            effects_stem = 'effects.wav'
        effects_input = ['-i',effects_stem]
        background = ('[2:a]aresample=48000,aformat=channel_layouts=stereo[fx];'
                      '[m][fx]amix=inputs=2:duration=first,volume=2[bed];[bed]')
    duration = count/24000
    mix = ('[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit[v][key];'
           f'[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.22,afade=t=in:d=0.25,afade=t=out:st={max(0,duration-1)}:d=1[m];'
           f'{background}[key]sidechaincompress=threshold=0.035:ratio=5:attack=20:release=350[bg];'
           '[v][bg]amix=inputs=2:duration=first[a]')
    ff('-i','voice.wav','-stream_loop','-1','-i',music,*effects_input,'-filter_complex',mix,'-map','[a]',
       '-t',duration,'-c:a','pcm_f32le','mix.wav',cwd=folder)
    before = measure(folder/'mix.wav')
    gain = target-before['lufs']
    ceiling = peak-.35
    for attempt in range(4):
        filters = f'volume={gain:.4f}dB'
        if before['dbtp'] + gain > ceiling:
            filters += f',aresample=192000,alimiter=limit={10**(ceiling/20):.7f}:level=0:attack=1:release=50'
        ff('-f','concat','-safe','0','-i','concat.txt','-i','mix.wav','-map','0:v','-map','1:a',
           '-af',filters,'-ar','48000','-c:v','copy','-c:a','aac','-b:a','192k',
           '-movflags','+faststart','final.mp4',cwd=folder)
        after = measure(folder/'final.mp4')
        if after['dbtp'] <= peak:
            break
        ceiling -= after['dbtp'] - peak + .25
    else:
        raise ValueError(f'Encoded peak exceeds requested ceiling: {after}')
    data = info(folder/'final.mp4')
    v, a = data['streams']
    if ((v['codec_name'],v['width'],v['height'],v['pix_fmt'],v['r_frame_rate'],a['codec_name'])
            != ('h264',1080,1920,'yuv420p','30/1','aac') or v['avg_frame_rate'] != '30/1'
            or int(v['nb_frames']) != round(count/800)
            or abs(float(a['duration'])-float(v['duration'])) > 1/30+.001):
        raise ValueError('Export stream, duration or frame count mismatch.')
    ff('-i',folder/'final.mp4','-map','0:v','-map','0:a','-f','null','-')
    save(folder/'audio.json',dict(target_lufs=target, maximum_dbtp=peak, before=before,
         final=after, applied_gain_db=gain, peak_limiter='alimiter' in filters, frames=int(v['nb_frames']),
         duration=duration, target_error_lu=round(after['lufs']-target,2)))
    (folder/'effects.wav').unlink(missing_ok=True)
    for name in ['voice.wav','mix.wav','concat.txt','captions.ass'] + [f'edit_{i:02}.mp4' for i in range(len(clips))]:
        (folder/name).unlink()

