import {installTreatment as installGraphics} from './documentary_prototype.mjs';
import {installTreatment as installReenactment} from './documentary_cinematic_sample.mjs';

function paintCaption(ctx, cue, frame, width) {
    ctx.font = 'bold 52px Arial';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    const space = ctx.measureText(' ').width;
    const lines = [[]];
    let lineWidth = 0;
    for (const word of cue.words) {
        const wordWidth = ctx.measureText(word.text).width;
        let line = lines.at(-1);
        if (line.length && lineWidth + space + wordWidth > 1400) {
            line = [];
            lines.push(line);
            lineWidth = 0;
        }
        lineWidth += (line.length ? space : 0) + wordWidth;
        line.push({word, wordWidth});
    }
    if (lines.length > 2) throw new Error('Caption exceeds the two-line region');
    for (const [index, line] of lines.entries()) {
        const length = line.reduce((total, item) => total + item.wordWidth, 0) + space * (line.length - 1);
        let x = (width - length) / 2;
        const y = 1019 - (lines.length - 1 - index) * 55;
        ctx.fillStyle = '#081019e8';
        ctx.fillRect(x - 19, y - 44, length + 38, 55);
        for (const {word, wordWidth} of line) {
            const age = frame - word.emphasis_frame;
            const emphasized = word.emphasis_frame !== undefined && age >= 0;
            const lift = emphasized && age < 8 ? 5 * Math.sin(Math.PI * age / 8) : 0;
            ctx.fillStyle = emphasized ? '#ffd28c' : '#f5f6f3';
            ctx.fillText(word.text, x, y - lift);
            x += wordWidth + space;
        }
    }
}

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
