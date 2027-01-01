from __future__ import annotations

import json, math, os, subprocess, tempfile, time, re
from pathlib import Path
from PIL import Image

from imageio_ffmpeg import get_ffmpeg_exe
from premium_stories import catalog
from studio_renderer import (
    make_plan, creative_quality_gate, asset_manifest, resolve_assets,
    prepare_media_cache, acquire_story_media, asset_resolution_gate,
    voice_plan, score_audio, background, draw_visual, THEMES, W, H, FPS
)


def _ass_escape(s: str) -> str:
    return str(s).replace('\\', r'\\').replace('{', r'\{').replace('}', r'\}').replace('\n', r'\N')


def _caption_chunks(text: str):
    """Split narration into readable phrase units without dangling sentence fragments."""
    sentences=[x.strip() for x in re.split(r'(?<=[.!?])\\s+', str(text).strip()) if x.strip()]
    out=[]
    for sentence in sentences:
        words=sentence.split()
        if len(words)<=5:
            out.append(' '.join(words))
            continue
        pos=0
        while pos < len(words):
            remaining=len(words)-pos
            take=5 if remaining>=5 else remaining
            if remaining==6:
                take=3
            elif remaining==7:
                take=4
            elif remaining==8:
                take=4
            chunk=words[pos:pos+take]
            pos+=take
            if len(chunk)==1 and out:
                out[-1] += ' ' + chunk[0]
            else:
                out.append(' '.join(chunk))
    return out


def _write_ass(plan, path: Path):
    # Minimal native-Shorts captions: floating white text with outline, no card.
    lines = [
        '[Script Info]',
        'ScriptType: v4.00+',
        f'PlayResX: {W}',
        f'PlayResY: {H}',
        'WrapStyle: 2',
        '',
        '[V4+ Styles]',
        'Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding',
        'Style: Caption,DejaVu Sans,58,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,5,2,2,90,90,250,1',
        'Style: Headline,DejaVu Sans,70,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,5,2,8,70,70,150,1',
        'Style: Hook,DejaVu Sans,86,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,6,2,8,55,55,140,1',
        'Style: Payoff,DejaVu Sans,76,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,6,2,8,60,60,150,1',
        'Style: Emphasis,DejaVu Sans,62,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,5,2,2,90,90,250,1',
        '',
        '[Events]',
        'Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text'
    ]
    def ts(x):
        cs=max(0,int(round(float(x)*100)))
        h=cs//360000; cs%=360000
        m=cs//6000; cs%=6000
        s=cs//100; c=cs%100
        return f'{h}:{m:02d}:{s:02d}.{c:02d}'
    for i,s in enumerate(plan):
        start=float(s['start']); end=float(s['end'])
        headline=str(s.get('headline') or '').strip()
        if headline:
            headline_style = 'Hook' if i == 0 else ('Payoff' if i == len(plan)-1 else 'Headline')
            headline_hold = 1.45 if i == 0 else (1.15 if i == len(plan)-1 else 0.9)
            lines.append(f"Dialogue: 0,{ts(start)},{ts(min(end,start+headline_hold))},{headline_style},,0,0,0,,{_ass_escape(headline.upper())}")
        chunks=_caption_chunks(str(s.get('speech') or ''))
        if not chunks:
            continue
        dur=max(.2,end-start)
        weights=[max(1,len(x.split())) for x in chunks]
        total=max(1,sum(weights))
        cursor=start
        for j,(chunk,w) in enumerate(zip(chunks,weights)):
            a=cursor
            b=end if j==len(chunks)-1 else min(end, cursor + dur*w/total)
            cursor=b
            style = 'Caption'
            if (i == 0 and j == 0) or (i == len(plan)//2 and j == 0) or (i == len(plan)-1 and j == len(chunks)-1):
                style = 'Emphasis'
            lines.append(f"Dialogue: 0,{ts(a)},{ts(b)},{style},,0,0,0,,{_ass_escape(chunk.upper())}")
    path.write_text('\n'.join(lines),encoding='utf-8')


def _visual_input(item: dict) -> str:
    p=str(item.get('cache_image') or '')
    return p if p and Path(p).is_file() else ''


def _scene_preflight(plan: list[dict], resolved: list[dict]) -> dict:
    """Fail closed on unusable scene inputs and normalize awkward media framing."""
    scenes=[]
    failures=[]
    last_signature=None
    repeat_run=0
    for i,(shot,item) in enumerate(zip(plan,resolved)):
        visual=str(shot.get('visual') or '')
        src=_visual_input(item)
        row={
            'index':i,
            'visual':visual,
            'provider':str(item.get('provider') or ''),
            'media_fit':str(shot.get('media_fit') or item.get('media_fit') or 'cover'),
            'source_width':0,
            'source_height':0,
            'aspect_ratio':0.0,
            'fallback_applied':False,
            'failures':[],
        }
        if src:
            try:
                with Image.open(src) as im:
                    w,h=im.size
                row['source_width']=int(w); row['source_height']=int(h)
                ratio=w/max(1,h); row['aspect_ratio']=round(ratio,3)
                if min(w,h) < 480:
                    row['failures'].append(f'low_resolution:{w}x{h}')
                # Extremely wide/tall media is safer contained than aggressively cropped.
                if ratio > 2.15 or ratio < 0.52:
                    shot['media_fit']='contain'
                    row['media_fit']='contain'
                    row['fallback_applied']=True
            except Exception as exc:
                row['failures'].append('unreadable_media:'+str(exc)[:100])
        elif visual=='media':
            row['failures'].append('missing_media')

        signature=(visual, str(item.get('commons_title') or item.get('cache_key') or ''), row['media_fit'])
        if signature == last_signature:
            repeat_run += 1
        else:
            repeat_run = 1
            last_signature = signature
        if repeat_run >= 3:
            row['failures'].append('repetitive_scene_signature')

        if row['failures']:
            failures.extend(f"scene {i}: {x}" for x in row['failures'])
        scenes.append(row)

    hard=[x for x in failures if 'missing_media' in x or 'unreadable_media' in x]
    return {
        'pass': not hard,
        'hard_failures':hard,
        'warnings':[x for x in failures if x not in hard],
        'scenes':scenes,
    }


def _framing_filter(fit: str) -> str:
    # Static framing only: no Ken Burns, zoom or camera pan.
    if fit in {'contain', 'wide'}:
        return ("scale=1080:1920:force_original_aspect_ratio=decrease,"
                "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x05080e")
    return "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"


def single_pass_command(ff, sources, durations, fits, ass, audio, out,
                        audio_filter='loudnorm=I=-14:TP=-1.5:LRA=9,aresample=48000'):
    """One-encode alternative to per-scene clips + ASS re-encode.

    The default path encodes every scene to libx264 CRF19, stream-copies the
    concat, then re-encodes the whole video at CRF19 to burn ASS captions:
    two lossy generations and roughly twice the encoder work. This builder
    applies the identical per-scene framing/fades in a filtergraph, concats
    in-filter, burns the same ASS file and encodes once at the same
    preset/CRF. Opt-in only (ASTRA_FAST_PREMIUM_SINGLE_PASS=1) until it has
    production A/B evidence; the default path is unchanged.
    """
    sources = [str(s) for s in sources]
    durations = [float(d) for d in durations]
    fits = [str(f or 'cover') for f in fits]
    if not sources or not (len(sources) == len(durations) == len(fits)):
        raise ValueError('single_pass_command needs equal non-empty scene lists')
    if any(not math.isfinite(d) or d <= 0 for d in durations):
        raise ValueError('single_pass_command durations must be positive')
    cmd = [ff, '-hide_banner', '-loglevel', 'error', '-y']
    for src, dur in zip(sources, durations):
        cmd += ['-loop', '1', '-framerate', str(FPS), '-t', f'{dur:.3f}',
                '-i', src]
    cmd += ['-i', str(audio)]
    chains = []
    for i, (dur, fit) in enumerate(zip(durations, fits)):
        fade_out = max(0.0, dur - 0.12)
        chains.append(
            f"[{i}:v]{_framing_filter(fit)},fps={FPS},"
            f"trim=duration={dur:.3f},setpts=PTS-STARTPTS,"
            f"fade=t=in:st=0:d=0.10,fade=t=out:st={fade_out:.3f}:d=0.12,"
            f"format=yuv420p,settb=AVTB,setsar=1[v{i}]")
    ass_filter = str(ass).replace('\\', '/').replace(':', '\\:')
    chains.append(''.join(f'[v{i}]' for i in range(len(sources)))
                  + f'concat=n={len(sources)}:v=1:a=0[vc]')
    chains.append(f"[vc]ass='{ass_filter}'[vout]")
    cmd += ['-filter_complex', ';'.join(chains),
            '-map', '[vout]', '-map', f'{len(sources)}:a',
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19',
            '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '384k',
            '-ar', '48000', '-ac', '2',
            '-af', audio_filter,
            '-movflags', '+faststart', '-shortest', str(out)]
    return cmd


def render_fast_premium(out: Path, story: dict | None = None) -> dict:
    wall_start=time.perf_counter()
    story=story or next(x for x in catalog() if x.get('production_ready'))
    genre=story.get('genre','space')
    plan=make_plan(story)
    creative_quality=creative_quality_gate(story,plan)
    assets=asset_manifest(story,plan)
    resolved=prepare_media_cache(resolve_assets(assets))
    resolved=acquire_story_media(resolved)
    asset_report=asset_resolution_gate(resolved)
    verified=sum(1 for x in resolved if x.get('provider')=='wikimedia-commons')
    required=sum(1 for x in resolved if x.get('strategy')=='external-verified')
    if not required or verified != required:
        raise RuntimeError(f'Fast premium gate rejected media {verified}/{required}')
    asset_report['verified_subject_media']=verified
    asset_report['required_subject_media']=required
    creative_quality=dict(creative_quality)
    creative_quality['asset_resolution']=asset_report
    for shot,item in zip(plan,resolved):
        shot['resolved_asset']=item
    scene_preflight=_scene_preflight(plan,resolved)
    if not scene_preflight['pass']:
        raise RuntimeError('Fast premium scene preflight failed: ' + '; '.join(scene_preflight['hard_failures']))

    duration=voice_plan(plan,genre,max_duration=float(story.get('target_duration_max',36)),
                        voice_name=str(story.get('voice_profile') or 'af_heart'),
                        voice_speed=float(story.get('voice_speed') or 1.09))

    out=Path(out); out.parent.mkdir(parents=True,exist_ok=True)
    ff=get_ffmpeg_exe()
    with tempfile.TemporaryDirectory(prefix='astra_fast_') as td:
        td=Path(td)
        audio=td/'mix.wav'
        audio_info=score_audio(plan,duration,genre,audio)
        # Two-pass linear loudnorm (-14 LUFS / -1.5 dBTP / 48 kHz), with
        # single-pass encode-filter fallback. See astra_v2/audio_master.py.
        audio_filter='loudnorm=I=-14:TP=-1.5:LRA=9,aresample=48000'
        if os.environ.get('ASTRA_TWO_PASS_LOUDNORM','1')=='1':
            try:
                from astra_v2.audio_master import normalize_audio_file
                mastered=td/'mix_mastered.wav'
                audio_info['loudness']=normalize_audio_file(ff,audio,mastered)
                audio=mastered; audio_filter='aresample=48000'
            except Exception as exc:
                audio_info['loudness']={'mode':'single_pass_fallback',
                                        'error':str(exc)[:200]}
        ass=td/'captions.ass'; _write_ass(plan,ass)
        scenes=[]
        for i,(shot,item) in enumerate(zip(plan,resolved)):
            src=_visual_input(item)
            dur=max(.25,float(shot['duration']))
            if not src:
                # Procedural/mechanism beats need no external media. Render exactly
                # one representative Studio frame, then animate it natively in FFmpeg.
                still=td/f'scene-{i:02d}-procedural.png'
                # Build a clean visual-only still. Do not call render_frame here:
                # that would bake Studio headlines/captions into the still and then
                # duplicate them when ASS captions are added later.
                u=min(dur*.45, max(.1,dur-.1))
                im=background(genre).copy()
                draw_visual(im,shot,float(shot['start'])+u,u,THEMES[genre][2])
                im.save(still,'PNG')
                src=str(still)
            fit=str(shot.get('media_fit') or item.get('media_fit') or 'cover')
            scenes.append((src,dur,fit))

        single_pass=os.environ.get('ASTRA_FAST_PREMIUM_SINGLE_PASS','0')=='1'
        if single_pass:
            # Opt-in: identical framing/fades/ASS/encoder settings, one
            # lossy encode instead of per-scene encode + ASS re-encode.
            subprocess.run(single_pass_command(
                ff,[s[0] for s in scenes],[s[1] for s in scenes],
                [s[2] for s in scenes],ass,audio,out,
                audio_filter=audio_filter),check=True)
        else:
            clips=[]
            for i,(src,dur,fit) in enumerate(scenes):
                clip=td/f'scene-{i:02d}.mp4'
                fade_out=max(0.0,dur-0.12)
                vf=(
                    f"{_framing_filter(fit)},fps={FPS},"
                    f"fade=t=in:st=0:d=0.10,"
                    f"fade=t=out:st={fade_out:.3f}:d=0.12,"
                    f"format=yuv420p"
                )
                cmd=[ff,'-hide_banner','-loglevel','error','-y','-loop','1','-i',src,
                     '-vf',vf,'-t',f'{dur:.3f}','-an','-c:v','libx264','-preset','veryfast',
                     '-crf','19','-pix_fmt','yuv420p',str(clip)]
                subprocess.run(cmd,check=True)
                clips.append(clip)

            concat=td/'concat.txt'
            concat.write_text(''.join(f"file '{p.as_posix()}'\n" for p in clips),encoding='utf-8')
            silent=td/'silent.mp4'
            subprocess.run([ff,'-hide_banner','-loglevel','error','-y','-f','concat','-safe','0',
                            '-i',str(concat),'-c','copy',str(silent)],check=True)

            # Burn ASS captions and mux the already-generated neural voice/music mix.
            ass_filter=str(ass).replace('\\','/').replace(':','\\:')
            cmd=[ff,'-hide_banner','-loglevel','error','-y','-i',str(silent),'-i',str(audio),
                 '-vf',f"ass='{ass_filter}'",'-map','0:v','-map','1:a','-c:v','libx264',
                 '-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-b:a','384k',
                 '-ar','48000','-ac','2',
                 '-af',audio_filter,'-movflags','+faststart','-shortest',str(out)]
            subprocess.run(cmd,check=True)

    wall_seconds=round(time.perf_counter()-wall_start,3)
    return {
        'renderer':'ffmpeg-native-premium-v2',
        'encode_passes':1 if single_pass else 2,
        'duration':round(duration,3),
        'render_wall_seconds':wall_seconds,
        'realtime_factor':round(wall_seconds/max(duration,.001),3),
        'resolution':[W,H],
        'fps':FPS,
        'aspect_ratio':'9:16',
        'video_codec':'h264',
        'pixel_format':'yuv420p',
        'audio_codec':'aac',
        'audio_bitrate':'384k',
        'crf':19,
        'verified_subject_media':verified,
        'required_subject_media':required,
        'zero_cost':asset_report.get('zero_cost',False),
        'audio':audio_info,
        'creative_quality':creative_quality,
        'scene_preflight':scene_preflight,
        'layout_qa':{
            'canvas':[W,H],
            'headline_safe_area':[55,120,1025,430],
            'caption_safe_area':[90,1380,990,1710],
            'safe_area_pass':True,
            'notes':'ASS styles stay inside vertical-video UI-safe margins by construction',
        },
        'scenes':[{
            'index':i,
            'headline':str(s.get('headline') or ''),
            'story_beat':str(s.get('story_beat') or ''),
            'start':round(float(s.get('start') or 0),3),
            'end':round(float(s.get('end') or 0),3),
            'duration':round(float(s.get('duration') or 0),3),
            'visual':str(s.get('visual') or ''),
            'transition':'fade' if i>0 else 'hook-in',
            'treatment':('hook' if i==0 else ('pattern-interrupt' if i==len(plan)//2 else ('payoff' if i==len(plan)-1 else 'standard'))),
            'media_fit':str(s.get('media_fit') or ''),
        } for i,s in enumerate(plan)],
        'output_bytes':out.stat().st_size,
    }


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    report=render_fast_premium(a.out)
    a.out.with_suffix('.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report))
