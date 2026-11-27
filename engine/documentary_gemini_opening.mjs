import {paintCaption} from './landscape_captions.mjs';

function shape(ctx, points, fill, edge = fill) {
    ctx.beginPath();
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = edge;
    ctx.stroke();
}

function agena(ctx, x, y, scale) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(scale, scale);
    shape(ctx, [[-154, -15], [-122, -40], [122, -40], [153, -21], [153, 21],
        [122, 40], [-122, 40], [-154, 15]], '#738e92', '#c1d7d3');
    shape(ctx, [[-154, -15], [-127, -15], [-127, 15], [-154, 15]], '#273e49');
    shape(ctx, [[-100, 10], [134, 10], [134, 25], [-100, 25]], '#4b646a');
    ctx.restore();
}

function gemini(ctx, x, y, angle) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(angle);
    shape(ctx, [[-125, -75], [-13, -63], [87, -28], [122, -23], [122, 23],
        [87, 28], [-13, 63], [-125, 75]], '#c9c3a9', '#f0ebd5');
    shape(ctx, [[-126, -73], [-47, -67], [-47, 67], [-126, 73]], '#556c77');
    shape(ctx, [[5, -40], [45, -24], [42, -3], [1, -15]], '#345363');
    shape(ctx, [[1, 15], [42, 3], [45, 24], [5, 40]], '#345363');
    ctx.restore();
}

function horizon(ctx, x, y, angle) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(angle);
    const sea = ctx.createLinearGradient(0, 0, 0, 650);
    sea.addColorStop(0, '#5195b5');
    sea.addColorStop(1, '#163748');
    ctx.fillStyle = sea;
    ctx.fillRect(-1400, 0, 2800, 1300);
    ctx.fillStyle = '#94bdcb';
    ctx.fillRect(-1400, 0, 2800, 10);
    ctx.restore();
}

function label(ctx, text, x, y, size = 28, color = '#e3ebdf') {
    ctx.font = `bold ${size}px Arial`;
    ctx.textAlign = 'left';
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
}

// Deliberately bounded illustrative motion. Neither scale nor rate is telemetry.
export function motionAt(time) {
    return {distance: 275 + 67 * time, roll: Math.min(1.22, .016 * time ** 2)};
}

export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d');
    const drawScene = window.render;
    const cut = data.shots[1].start_frame;
    window.render = time => {
        const frame = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const seconds = frame / data.fps;
        const {distance, roll} = motionAt(seconds);
        ctx.save();
        if (frame < cut) {
            drawScene(seconds);
            ctx.fillStyle = '#334b58';
            ctx.fillRect(508, 103, 904, 344);
            ctx.save();
            ctx.beginPath();
            ctx.rect(528, 123, 864, 304);
            ctx.clip();
            ctx.fillStyle = '#111d2b';
            ctx.fillRect(528, 123, 864, 304);
            horizon(ctx, 960, 343, -roll);
            agena(ctx, 1040 + (distance - 275) * 1.9, 228, 1 - .12 * seconds);
            ctx.restore();
            label(ctx, 'GEMINI VIII  /  STYLIZED REENACTMENT', 104, 82, 26, '#f3e1b9');
        } else {
            ctx.fillStyle = '#111d2b';
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            horizon(ctx, 960, 770, 0);
            const targetX = 778 + distance;
            gemini(ctx, 698, 477, roll);
            agena(ctx, targetX, 477, 1);
            label(ctx, 'GEMINI', 614, 290, 37);
            label(ctx, 'AGENA', targetX - 63, 290, 37);
            label(ctx, 'ILLUSTRATIVE EXTERIOR VIEW', 104, 82, 26, '#f3e1b9');
        }
        const cue = data.openingCues.find(item => frame >= item.start_frame && frame < item.end_frame);
        if (cue) paintCaption(ctx, cue, frame, canvas.width);
        ctx.restore();
    };
}
