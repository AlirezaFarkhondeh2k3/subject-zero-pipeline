"""V7.4 event-driven foley with the approved V7.2 continuous score/mix.
All foley placement uses the integer 24 fps / 48 kHz clock.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from render_v72 import continuous_score, rms, loudnorm, SR, FPS
from v4_cache import save

SAMPLES_PER_FRAME=SR//FPS


def sfx_module(source,seed):
    path=Path(source).parents[2]/'core/audio/sfx.py'
    spec=importlib.util.spec_from_file_location('v74_local_sfx',path)
    if not spec or not spec.loader:raise RuntimeError('Cannot load approved SFX source')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    if m.SR!=SR:raise RuntimeError('SFX sample rate differs from master clock')
    m._rng=np.random.default_rng(seed)
    return m


def foley_schedule(data,trace):
    """Build deterministic cue requests, before synthesis or placement."""
    requests=[]
    for shot, tr in zip(data['shots'],trace['shots']):
        if shot['id']!=tr['id']:raise ValueError('Trace/shot ID mismatch')
        explicit=[]
        for e in shot['events']:
            cue=e.get('sound','none')
            if cue=='none':continue
            start=e['sound_frame'];hit=start
            if e['kind']=='release' and cue=='impact':
                landing=next((x for x in tr['contacts'] if x['event']==e['id'] and x['kind']=='landing'),None)
                if landing is None:raise ValueError('Missing landing for '+e['id'])
                hit=landing['frame']
            explicit.append(dict(id=e['id'],scene=shot['id'],origin='event',cue=cue,start_frame=start,hit_frame=hit))
        requests.extend(explicit)
        a=round(shot['action']*FPS);h=round(shot['hit']*FPS);cue=shot.get('sound','none')
        if cue!='none' and not any(x['cue']==cue and (abs(x['start_frame']-a)<=1 or abs(x['hit_frame']-h)<=1) for x in explicit):
            requests.append(dict(id=shot['id']+'_scene',scene=shot['id'],origin='scene',cue=cue,start_frame=a,hit_frame=h))
        for i,e in enumerate(tr['contacts']):
            if e['kind']=='gait':
                requests.append(dict(id=e['event']+'_step_'+str(i),scene=shot['id'],origin='gait',cue='footsteps',start_frame=e['frame'],hit_frame=e['frame']))
    return sorted(requests,key=lambda x:(x['start_frame'],x['scene'],x['id']))


def synth_parts(m,cue,a,h):
    """Same approved synth vocabulary and gains; frames for every component."""
    d=(h-a)/FPS
    if cue=='announcement':return [('tone',m.quindar(.65,840),a,.11,0),('reply',m.quindar(.4,640),a+6,.09,0)]
    if cue=='electric':return [('click',m.clack(.7),a,.12,0),('tone',m.quindar(.6,1250),a,.10,0)]
    if cue=='arrival':return [('rumble',m.rumble(max(.6,d)),a,.23,0),('whoosh',m.whoosh(max(.25,d)),a,.12,-.15),('hit',m.thump(.8,100),h,.18,0)]
    if cue=='door':return [('creak',m.creak(max(.3,d)),a,.13,0),('latch',m.clack(.9),h,.14,0)]
    if cue=='tension':return [('whoosh',m.whoosh(.6),a,.09,0),('thump',m.thump(.6,95),h,.12,0)]
    if cue=='reveal':return [('tone',m.quindar(.5,1050),a,.10,0),('ding',m.ding(.6),h,.08,0)]
    if cue=='phone':return [('ring1',m.quindar(.45,860),a,.13,0),('ring2',m.quindar(.42,1050),a+7,.11,0)]
    if cue=='alarm':return [('alarm1',m.quindar(.55,620),a,.11,0),('alarm2',m.quindar(.55,780),a+14,.11,0)]
    if cue=='power':return [('rumble',m.rumble(.8),a,.15,0),('click',m.clack(.5),h,.11,0)]
    if cue=='impact':return [('whoosh',m.whoosh(.45),a,.10,0),('thump',m.thump(.75,85),h,.18,0)]
    if cue=='footsteps':return [('step',m.step(.7),a,.11,0)]
    raise ValueError('Unsupported foley cue '+cue)


def render_foley(source,data,trace,seed):
    n=data['duration_frames']*SAMPLES_PER_FRAME;m=sfx_module(source,seed)
    foley=np.zeros((n,2),dtype=np.float32);ledger=[]
    for q in foley_schedule(data,trace):
        for label,x,frame,gain,pan in synth_parts(m,q['cue'],q['start_frame'],q['hit_frame']):
            start=frame*SAMPLES_PER_FRAME;x=np.asarray(x,dtype=np.float32);end=min(n,start+len(x))
            if start<0 or start>=n or end<=start or x.ndim!=1 or not np.isfinite(x).all():
                raise ValueError(f'Invalid/silent trimmed cue {q["id"]}/{label} at frame {frame}')
            written=x[:end-start];peak=float(np.max(np.abs(written)))
            if peak<=1e-8:raise ValueError(f'Silent trimmed cue {q["id"]}/{label}')
            onset=int(np.flatnonzero(np.abs(written)>=peak*.01)[0])
            left=np.cos((pan+1)*np.pi/4)*1.414;right=np.sin((pan+1)*np.pi/4)*1.414
            foley[start:end,0]+=written*gain*left;foley[start:end,1]+=written*gain*right
            ledger.append(dict(cue_id=q['scene']+'/'+q['id']+'/'+label,scene=q['scene'],source=q['origin'],source_event=q['id'],cue=q['cue'],component=label,scheduled_frame=frame,actual_sample_offset=start,written_samples=end-start,untrimmed_samples=len(x),audible_onset_offset_samples=onset,expected_onset_tolerance_samples=SAMPLES_PER_FRAME,peak_before_duck=peak*gain))
    return foley,ledger,m


def mix_audio(source,out,data,voice,trace):
    source=Path(source);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    dur=data['duration'];shots=data['shots'];n=data['duration_frames']*SAMPLES_PER_FRAME
    if len(voice)!=n:raise ValueError('Voice/frame duration mismatch')
    seed=int.from_bytes(hashlib.sha256(json.dumps(data,sort_keys=True,allow_nan=False).encode()).digest()[:8],'little')
    # Approved score uses its own fixed seed (11); SFX/ambience use this recipe seed.
    score=continuous_score(source,out,data)
    foley,ledger,m=render_foley(source,data,trace,seed)
    noise,bp,limit=m.noise,m.bp,m.limit
    save(out/'sfx_events.json',dict(schema=1,seed=seed,sample_rate=SR,fps=FPS,events=ledger))
    t=np.arange(n,dtype=np.float32)/SR
    # Continuous environmental bed with scene-dependent, crossfaded tone.
    levels={'station':.25,'bedroom':.45,'city':.15,'bunker':.8,'laboratory':.7,'forest':.08,'spaceship':.92}
    blend=np.full(n,levels[shots[0]['environment']],dtype=np.float32)
    for prev,nxt in zip(shots,shots[1:]):
        at=nxt['start'];blend+=(levels[nxt['environment']]-levels[prev['environment']])*np.clip((t-(at-.55))/1.1,0,1)
    blend=np.clip(blend,0,1)
    air=bp(noise(dur),85,650);air/=max(rms(air),1e-8)
    room=bp(noise(dur),45,280);room/=max(rms(room),1e-8)
    amb=(air*(1-blend)+room*blend)*.009 + .003*np.sin(2*np.pi*59.7*t)
    amb=np.column_stack((amb,amb*.93+bp(noise(dur),120,420)*.008)).astype(np.float32)
    amb*= (np.clip(t/.05,0,1)*np.clip((dur-t)/.22,0,1))[:,None]
    # Dry centered narration, with mild compression; no scene-shaped voice envelopes.
    voice=sosfilt(butter(2,65,'high',fs=SR,output='sos'),voice).astype(np.float32)
    active=np.abs(voice)>.014
    speech_rms=rms(voice[active]) if active.any() else rms(voice)
    if speech_rms<.005:raise RuntimeError('Narration is silent')
    voice*=.145/speech_rms
    voice=(.78*np.tanh(voice/.78)).astype(np.float32)
    vob=np.column_stack((voice,voice))
    # Smooth RMS envelope rather than a binary per-scene switch. Music stays audible.
    power=uniform_filter1d(voice*voice,size=int(.055*SR))
    act=np.clip((np.sqrt(np.maximum(power,0))-.008)/.07,0,1)
    act=uniform_filter1d(maximum_filter1d(act,size=int(.22*SR)),size=int(.20*SR))
    duck=1-.34*act
    score*=.047/max(rms(score),1e-8)
    score*=duck[:,None]
    foley*=.60*(1-.20*act[:,None])
    mix=vob+score+foley+amb
    mix=np.stack([limit(mix[:,c],.92) for c in range(2)],1)
    for name,stem in [('narration',vob),('score',score),('foley',foley),('ambience',amb),('mix',mix)]:
        if stem.shape!=(n,2) or not np.isfinite(stem).all():raise ValueError('Invalid '+name)
        sf.write(out/(name+'.wav'),stem,SR,subtype='PCM_24')
    # Verify the actual music bed has no silent interior 250ms window.
    k=SR//4;interior=score[k:-k];m=len(interior)//k
    floor=float(np.sqrt(np.mean(interior[:m*k].reshape(m,k,2)**2,axis=(1,2))).min())
    print(f'Continuous music minimum interior 250ms RMS: {20*np.log10(max(floor,1e-12)):.1f} dBFS',flush=True)
    if floor<.003:raise RuntimeError('Music bed unexpectedly silent')
    return out/'mix.wav',dict(sfx_components=len(ledger),sfx_seed=seed,minimum_music_250ms_rms_dbfs=round(float(20*np.log10(floor)),2),mixed_score_rms=round(rms(score),5),narration_active_rms=round(rms(voice[np.abs(voice)>.014]),5))

