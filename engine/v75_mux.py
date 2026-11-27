"""Two-pass normalization and decoded AAC acceptance for the guarded runner."""
import math

from run_lemo_reference_fixed import loudness_filter, measure
from v4_cache import save
from v74_media import command


TRUE_PEAK_TARGETS = (-1.5, -2.0)


class LoudnessError(ValueError):
    pass


def encode_mux(folder, name, picture, mix, policy):
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y']
    if picture:
        cmd += ['-i', picture, '-i', mix, '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy']
    else:
        cmd += ['-i', mix]

    attempts = []
    for target in TRUE_PEAK_TARGETS:
        measured = measure(mix, true_peak=target)
        fields = ('measured_I', 'measured_TP', 'measured_LRA', 'measured_thresh', 'offset')
        keys = ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset')
        values = ':'.join(f'{field}={measured[key]}' for field, key in zip(fields, keys))
        normalization = f'{loudness_filter(target)}:{values}:linear=true'
        command(cmd + ['-af', normalization, '-c:a', 'aac', '-b:a', '320k', '-ar', '48000',
                       '-movflags', '+faststart', folder / name], folder)
        decoded = measure(folder / name)
        lufs, peak = float(decoded['input_i']), float(decoded['input_tp'])
        attempts.append(dict(target_dbtp=target, lufs=decoded['input_i'], dbtp=decoded['input_tp']))
        save(folder / 'normalization.json', attempts)
        # Same decoded loudness limits as check_media. The final audit measures independently.
        if (math.isfinite(lufs) and math.isfinite(peak)
                and policy['lufs_min'] <= lufs <= policy['lufs_max']
                and peak <= policy['true_peak_max']):
            save(folder / 'loudness.json', decoded)
            return

    raise LoudnessError(f'Decoded AAC failed loudness QC after {len(attempts)} attempts '
                        f'({lufs} LUFS, {peak} dBTP)')
