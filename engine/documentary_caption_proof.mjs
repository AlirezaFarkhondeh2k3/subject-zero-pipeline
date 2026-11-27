import {installTreatment as installGraphics} from './documentary_prototype.mjs';
import {installTreatment as installReenactment} from './documentary_cinematic_sample.mjs';

import {paintCaption} from './landscape_captions.mjs';

export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d');
    const base = window.render;
    installGraphics(canvas, data);
    const graphics = window.render;
    window.render = base;
    installReenactment(canvas, data);
    const reenactment = window.render;
    window.render = time => {
        const frame = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const shot = data.shots.find(s => frame >= s.start_frame && frame < s.end_frame);
        ctx.save();
        if (data.captionProofReenactments.includes(shot.id)) {
            reenactment(frame / data.fps);
        } else {
            graphics(frame / data.fps);
            // The original graphics footer sits below the detail and dividing rule.
            ctx.fillStyle = '#0e1823';
            ctx.fillRect(0, 921, canvas.width, canvas.height - 921);
        }
        const cue = data.captionProofCues.find(c => frame >= c.start_frame && frame < c.end_frame);
        if (cue) paintCaption(ctx, cue, frame, canvas.width);
        ctx.restore();
    };
}
