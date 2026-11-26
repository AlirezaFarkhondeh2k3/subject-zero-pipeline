import re
import wave

from generate_short_v3 import ass_time, srt_time


def capture(pipe, inputs, folder):
    import numpy as np
    from v4_cache import save
    chunks = []
    frames = 0
    with wave.open(str(folder / 'voice.wav'), 'wb') as wav:
        wav.setparams((1, 2, 24000, 0, 'NONE', ''))
        for result in pipe(inputs['text'], voice=inputs['voice'], speed=inputs['speed']):
            audio = np.asarray(result.audio, dtype=np.float32).reshape(-1)
            if not len(audio) or not np.isfinite(audio).all():
                raise ValueError('Kokoro returned invalid samples.')
            rows = [[t.text, getattr(t,'start_ts',None), getattr(t,'end_ts',None)]
                    for t in (getattr(result,'tokens',None) or [])]
            chunks.append(dict(offset=frames / 24000, duration=len(audio) / 24000, tokens=rows))
            wav.writeframes(np.clip(np.rint(audio * 32768), -32768, 32767).astype('<i2').tobytes())
            frames += len(audio)
    if not frames:
        raise ValueError('Empty Kokoro result.')
    save(folder / 'tokens.json', chunks)


def norm(text):
    return ''.join(c for c in text.casefold() if c.isalnum())


def timestamps(text, chunks, duration):
    words = text.split()
    letters = ''.join(map(norm, words))
    anchors = []
    observed = ''
    for chunk in chunks:
        for token, a, b in chunk['tokens']:
            start = len(observed)
            observed += norm(token)
            if start < len(observed) and a is not None and b is not None and 0 <= a < b <= chunk['duration'] + .03:
                anchors.append((start, len(observed), chunk['offset'] + a,
                                chunk['offset'] + min(b, chunk['duration'])))
    if observed != letters:
        from difflib import SequenceMatcher
        # Number expansion or a missing token can leave the surrounding words usable.
        aligned = []
        for src, dst, size in SequenceMatcher(None,observed,letters,autojunk=False).get_matching_blocks():
            aligned.extend((a+dst-src,b+dst-src,t,u) for a,b,t,u in anchors
                           if src <= a < b <= src+size)
        anchors = aligned
    rows = []
    pos = 0
    previous = 0
    for word in words:
        end = pos + len(norm(word))
        hits = [t for t in anchors if pos <= t[0] < t[1] <= end]
        if (hits and sum(b-a for a,b,_,_ in hits)==end-pos
                and previous <= hits[0][2] < hits[-1][3] <= duration):
            rows.append([word, hits[0][2], hits[-1][3], 'kokoro'])
            previous = hits[-1][3]
        else:
            rows.append([word, None, None, 'estimated'])
        pos = end
    # Interpolate only missing runs, bounded by the nearest measured word.
    i = 0
    while i < len(rows):
        if rows[i][1] is not None:
            i += 1
            continue
        j = i + 1
        while j < len(rows) and rows[j][1] is None:
            j += 1
        a = rows[i-1][2] if i else 0
        b = rows[j][1] if j < len(rows) else duration
        weights = [max(2, len(row[0])) ** .65 for row in rows[i:j]]
        scale = (b-a) / sum(weights)
        for row, weight in zip(rows[i:j], weights):
            row[1], row[2] = a, a + weight * scale
            a = row[2]
        i = j
    return rows


HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Arial Black,115,&H00FFFFFF,&H0000D7FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,8,1,2,120,170,430,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"""


def captions(scenes, folder):
    from PIL import ImageFont
    font = ImageFont.truetype('ariblk.ttf', 115)
    # Leave room for the outline and shadow inside the existing safe margins.
    width = 1080 - 120 - 170 - 20
    events = [HEADER]
    cues = []
    offset = 0
    for rows, duration, keywords in scenes:
        display = [r[0].upper().translate(str.maketrans({'{':'(', '}':')', '\\':'/'})) for r in rows]
        group = []
        for i, row in enumerate(rows):
            group.append(row)
            first = i+1-len(group)
            if font.getlength(' '.join(display[first:i+2])) <= width and len(group) < 3 and i+1 < len(rows) and not re.search(r'[.!?,;:]$', row[0]) and rows[i+1][1]-row[2] < .25:
                continue
            clean = display[first:i+1]
            scale = min(100, int(100 * width / max(1, font.getlength(' '.join(clean)))))
            layout = r'{\q2\fscx' + str(scale) + '}'
            cues.append(f'{len(cues)+1}\n{srt_time(offset+group[0][1])} --> {srt_time(offset+group[-1][2])}\n'+' '.join(clean)+'\n')
            for j, (word, a, b, _) in enumerate(group):
                color = '5050FF' if norm(word) in {'dead','gone','alone','vanished','forever'} and norm(word) in keywords else '00D7FF'
                styled = clean.copy()
                styled[j] = r'{\c&H' + color + '&}' + clean[j] + r'{\c&HFFFFFF&}'
                pop = rf'{{\fscx{scale*.97:.3f}\fscy97\t(0,75,\fscx{scale}\fscy100)}}' if j == 0 else ''
                def event(left, right, content):
                    if ass_time(offset+left) != ass_time(offset+right):
                        events.append(f'Dialogue: 0,{ass_time(offset+left)},{ass_time(offset+right)},Default,,0,0,0,,{content}')
                event(a, b, layout + pop + ' '.join(styled))
                if j+1 < len(group):
                    event(b, group[j+1][1], layout + ' '.join(clean))
            group = []
        offset += duration
    (folder/'captions.ass').write_text('\n'.join(events)+'\n', encoding='utf-8')
    (folder/'captions.srt').write_text('\n'.join(cues), encoding='utf-8')

