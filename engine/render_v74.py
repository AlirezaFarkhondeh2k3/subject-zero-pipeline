"""V7.4B: strict authoring, speech-clock compilation and guarded media generation.
The approved V7.2 rendering entry point remains unchanged.
"""
from __future__ import annotations
import argparse
import copy
import math
from pathlib import Path
import sys

from v74_contract import CATALOG, LIMITS, ContractError, check, load, norm, validate

FPS = CATALOG['fps']
SR = CATALOG['sample_rate']
LEAD = .06  # Exact V7.2 timeline lead; tested against the actual legacy timeline.
CONTACT_KINDS = {'grab','release','handoff','interact','sit','stand','fall'}


def frame_at(seconds):
    """Ceil to the first visible frame at/after requested time, tolerating float noise."""
    return math.ceil(seconds * FPS - 1e-8)


def validate_word_rows(story, voice48k, rows):
    import numpy as np
    voice = np.asarray(voice48k)
    check(voice.ndim == 1 and voice.size > 0 and voice.dtype.kind in 'f' and bool(np.isfinite(voice).all()),
          'INVALID_VOICE','/voice','Expected finite nonempty mono 48 kHz samples')
    words = ' '.join(s['text'] for s in story['scenes']).split()
    check(isinstance(rows,list) and len(rows)==len(words),'WORD_ALIGNMENT','/word_rows','Word row count differs from narration')
    last = 0.0
    for i,(row,word) in enumerate(zip(rows,words)):
        p=f'/word_rows/{i}'
        check(isinstance(row,(list,tuple)) and len(row)==4,'WORD_ALIGNMENT',p,'Expected [word,start,end,source]')
        text,a,b,source=row
        check(text==word,'WORD_ALIGNMENT',p+'/0','Word differs from exact approved narration')
        check(type(a) in (int,float) and type(b) in (int,float) and math.isfinite(a) and math.isfinite(b),
              'WORD_ALIGNMENT',p,'Expected finite word times')
        check(last-1e-8<=a<b<=len(voice)/SR+1e-8,'WORD_ALIGNMENT',p,'Word interval is empty, unordered or outside audio')
        check(source in ('kokoro','estimated'),'WORD_ALIGNMENT',p+'/3','Unknown word timing source')
        last=b
    check(sum(row[3]=='kokoro' for row in rows)/len(rows)>=.8,'WORD_ALIGNMENT','/word_rows','Less than 80% native timing')
    return voice


def resolve_cue(ref, rows, start_frame, end_frame, pointer):
    index=ref['word_index']; word,a,b,source=rows[index]
    requested=a+ref.get('offset_ms',0)/1000
    frame=frame_at(requested)
    check(start_frame<=frame<end_frame,'EVENT_OUT_OF_SCENE',pointer,
          f'Requested {requested:.6f}s -> frame {frame}, outside [{start_frame},{end_frame}); edit cue offset or narration')
    return dict(word_index=index,word=word,word_start=a,word_end=b,source=source,
                offset_ms=ref.get('offset_ms',0),requested_seconds=requested,
                frame=frame,quantization_ms=round((frame/FPS-requested)*1000,6))


def validate_temporal_channels(events):
    """Reject interval conflicts before the B sampler. Geometry/ownership remains B's job."""
    channels={}
    for e in events:
        kind=e['kind']; actor=e['actor']; hand=e.get('hand','right'); p=e['pointer']
        keys=[]
        if kind in ('walk','run','sit','stand','fall'):
            keys += [(actor,'body')]
        if kind in ('grab','interact'):
            keys += [(actor,'body'),(actor,'hand',hand)]
        if kind=='handoff':
            keys += [(actor,'body'),(e['other'],'body'),(e['other'],'hand',hand)]
        if kind=='react': keys += [(actor,'reaction')]
        if 'object' in e and kind!='react': keys += [('prop',e['object'])]
        start=e['at_frame']; end=e.get('until_frame',start)
        for key in keys:
            for a,b,other in channels.get(key,[]):
                # An interval completes before a new begin at the same frame. A release
                # at a boundary is ordered by B's complete/release/begin replay.
                overlap=(max(a,start)<min(b,end) or (a==b==start==end)
                         or (a==b and start<a<end) or (start==end and a<start<b))
                check(not overlap,'EVENT_CONFLICT',p,
                      f'Overlapping channel {key} with {other}; separate the events')
            channels.setdefault(key,[]).append((start,end,e['id']))


def compile_timeline(story, voice48k, word_rows):
    """Compile raw voice/tokens using V6.2 compaction + V7.2 cuts and caption grouping.

    The caller supplies raw mono 48 kHz voice and native/estimated word rows. This
    function performs compaction exactly once. The return includes the original
    legacy data fields, new globally resolved event times, and a pending pose flag.
    """
    validate(story)
    voice=validate_word_rows(story,voice48k,word_rows)
    from render_snow_globe_v62 import compact_pauses
    from render_v72 import timeline
    # Avoid changing supplied story, waveform or row list.
    voice,rows,removed=compact_pauses(voice.copy(),copy.deepcopy(word_rows))
    validate_word_rows(story,voice,rows)
    try:
        data,cues,padded,stats=timeline(voice,rows,copy.deepcopy(story))
    except RuntimeError as e:
        if 'too short' in str(e):
            raise ContractError('SHOT_TOO_SHORT','/scenes',str(e)) from e
        raise
    duration_frames=round(data['duration']*FPS)
    check(len(padded)==duration_frames*(SR//FPS),'CLOCK_MISMATCH','/duration','Audio samples must equal integer frame clock')
    padded_rows=[[w,a+LEAD,b+LEAD,src] for w,a,b,src in rows]
    warnings=[]; offset=0
    for i,(shot,scene) in enumerate(zip(data['shots'],story['scenes'])):
        p=f'/scenes/{i}'
        count=len(scene['text'].split()); group=padded_rows[offset:offset+count]; offset+=count
        sf=round(shot['start']*FPS); ef=round(shot['end']*FPS)
        check(ef-sf>=LIMITS['minimum_scene_frames'],'SHOT_TOO_SHORT',p,'Rewrite scene: less than 1.5 seconds')
        shot.update(start_frame=sf,end_frame=ef,word_rows=group,
                    raw_word_rows=copy.deepcopy(word_rows[offset-count:offset]),
                    gait_contacts=[],pose_status='pending')
        if 'timing' in scene['camera']:
            q=p+'/camera/timing'; timing=scene['camera']['timing']
            a=resolve_cue(timing['at'],group,sf,ef,q+'/at')
            b=resolve_cue(timing['until'],group,sf,ef,q+'/until')
            for key,record in (('at',a),('until',b)):
                check(record['source']=='kokoro','CAMERA_CUE_NOT_NATIVE',q+'/'+key,
                      'Timed camera requires native Kokoro word timestamps')
            check(b['frame']-a['frame']>=LIMITS['minimum_camera_move_frames'],
                  'CAMERA_WINDOW_TOO_SHORT',q+'/until','Camera glide needs at least 18 frames in spoken order')
            shot['camera_timing']=dict(at_frame=a['frame'],until_frame=b['frame'],at_resolved=a,until_resolved=b)
        # Legacy clamping stays unchanged and is made visible in the audit.
        shot['legacy_cues']={}
        for field,target in [('action_word','action'),('hit_word','hit')]:
            idx=next(n for n,r in enumerate(group) if norm(r[0])==norm(scene[field]))
            shot['legacy_cues'][target]={'word_index':idx,'word':group[idx][0],
                'original_seconds':group[idx][1],'clamped_seconds':shot[target],
                'source':group[idx][3]}
        events=[]
        for j,e in enumerate(scene.get('events',[])):
            q=f'{p}/events/{j}'; item=copy.deepcopy(e); item['pointer']=q
            start=resolve_cue(e['at'],group,sf,ef,q+'/at'); item['at_resolved']=start; item['at_frame']=start['frame']
            if 'until' in e:
                end=resolve_cue(e['until'],group,sf,ef,q+'/until'); item['until_resolved']=end; item['until_frame']=end['frame']
                check(end['frame']-start['frame']>=LIMITS['minimum_event_frames'],'EVENT_TOO_SHORT',q+'/until',
                      'Event must span at least two frames, in spoken order')
            # For explicit sound cues, B schedules on contact/completion or onset.
            item['sound_frame']=item.get('until_frame',item['at_frame']) if e['kind'] in CONTACT_KINDS else item['at_frame']
            if e['kind'] in CONTACT_KINDS:
                for k in ('at_resolved','until_resolved'):
                    if k in item and item[k]['source']=='estimated':
                        warnings.append(dict(code='ESTIMATED_CONTACT_CUE',pointer=q+'/'+('at' if k=='at_resolved' else 'until'),frame=item[k]['frame'],event=e['id']))
            events.append(item)
        validate_temporal_channels(events)
        shot['events']=sorted(events,key=lambda e:(e['at_frame'],0 if e['kind']=='release' else 1,e['id']))
    check(offset==len(padded_rows),'CLOCK_MISMATCH','/word_rows','Scene word groups do not cover narration')
    data.update(schema=2,fps=FPS,sample_rate=SR,duration_frames=duration_frames,pose_status='pending')
    stats.update(silence_removed_seconds=round(removed,3),voice=story.get('voice','am_michael'),
                 frames=duration_frames,timing_warnings=warnings,pose_status='pending')
    return data,cues,padded,stats


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('story',type=Path)
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent)
    p.add_argument('--_worker',action='store_true',help=argparse.SUPPRESS)
    modes=p.add_mutually_exclusive_group(required=True)
    for mode in ('validate-only','audio-only','preview','final'):modes.add_argument('--'+mode,action='store_true')
    p.add_argument('--resume',action='store_true',help='Reuse verified stages (default)')
    p.add_argument('--status',action='store_true',help='Inspect recorded stage generations without rendering')
    p.add_argument('--rebuild-stage',action='append',choices=('voice','timeline','mix','picture','join','mux','qc'),default=[])
    a=p.parse_args(argv)
    if (a.validate_only and (a.status or a.resume or a.rebuild_stage)) or (a.status and (a.resume or a.rebuild_stage or a._worker)) or (a.resume and a.rebuild_stage) or (a.audio_only and set(a.rebuild_stage)&{'picture','join'}):p.error('Incompatible mode/options')
    from v75_safety import SafetyStop
    try:
        story=validate(load(a.story))
        if a.validate_only:
            print(f'Validated schema 2: {story["id"]} | {len(story["scenes"])} scenes | '
                  f'{sum(len(s.get("events",[])) for s in story["scenes"])} authored events. '
                  'Structural validation only; measured timing and physical contact remain pending.')
            return 0
        from v74_media import preflight
        from v75_runner import worker,status,record_stop
        from v75_safety import guarded_run
        from v4_cache import exclusive
        root=a.root.resolve();profile='audio' if a.audio_only else 'preview' if a.preview else 'final'
        if a.status:
            import json
            print(json.dumps(status(root,story,profile),indent=2));return 0
        if a._worker:return worker(story,root,profile,a.rebuild_stage)
        import os
        if os.name!='nt':raise SafetyStop('Windows Job Object required for actual media modes')
        preflight(root,profile)
        flag='--audio-only' if a.audio_only else '--preview' if a.preview else '--final'
        try:
            with exclusive(root/'cache/v74'):
                try:
                    code=guarded_run([sys.executable,'-B',str(Path(__file__).resolve()),str(a.story.resolve()),flag,'--root',str(root),'--_worker',*[x for stage in a.rebuild_stage for x in ('--rebuild-stage',stage)]],root)
                except SafetyStop as e:
                    record_stop(root,story,profile,3,str(e));raise
                if code:record_stop(root,story,profile,code,'Owned worker stopped; use --status and resume after checking cause')
                return code
        except RuntimeError as e:
            if isinstance(e,SafetyStop):raise
            if 'writer is active' in str(e):raise SafetyStop(str(e)) from e
            raise
    except ContractError as e:print(e,file=sys.stderr);return 2
    except (SafetyStop,OSError) as e:print(f'SAFETY_OR_DEPENDENCY_STOP: {e}',file=sys.stderr);return 3
    except KeyboardInterrupt:return 130
    except Exception as e:
        print(f'RENDER_FAILURE: {type(e).__name__}: {e}',file=sys.stderr);return 4


if __name__=='__main__':
    sys.exit(main())
