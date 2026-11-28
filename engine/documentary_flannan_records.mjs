import {ease, label, line, shape, vignette} from './documentary_centralia_proof.mjs';
import {paintCaption} from './landscape_captions.mjs';

const W = 1920, H = 1080;

function fill(ctx, color, x, y, w, h) {
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, h);
}

function slate(ctx) {
    fill(ctx, '#655647', 0, 0, W, H);
    for (let i = 0; i < 110; i++) {
        const y = 17 + i * 87.31 % H, x = i * 117.65 % W;
        line(ctx, [[x, y], [Math.min(W, x + 480), y - 8]], i % 9 ? '#8b735547' : '#3d3734', i % 5 + 2);
    }
    shape(ctx, [[414, 274], [1478, 246], [1534, 791], [439, 873]], '#41423c');
    shape(ctx, [[447, 310], [1448, 285], [1495, 763], [468, 837]], '#2f3b3c');
    line(ctx, [[508, 499], [1421, 472]], '#9dac9478', 5);
    line(ctx, [[519, 654], [1440, 612]], '#9dac9478', 5);
    label(ctx, '15 December 1900', 513, 444, 68, '#dde0bd');
    label(ctx, 'Illustrative summary of the slate', 93, 185, 44);
    shape(ctx, [[1529, 809], [1711, 795], [1717, 810], [1534, 826]], '#e4d7b8');
}

function lookout(ctx) {
    const sky = ctx.createLinearGradient(0, 0, 0, H);
    sky.addColorStop(0, '#233044');
    sky.addColorStop(.56, '#53616a');
    sky.addColorStop(1, '#222a35');
    fill(ctx, sky, 0, 0, W, H);
    shape(ctx, [[0, 591], [996, 551], [1920, 574], [1920, 1080], [0, 1080]], '#3b4d59');
    for (let i = 0; i < 120; i++) {
        const x = i * 133.89 % W, y = 595 + i * 71.34 % 485;
        line(ctx, [[x, y], [x + 18 + i % 34, y + 1]], '#718d8f', 2.5);
    }
    shape(ctx, [[683, 647], [1007, 504], [1176, 566], [1265, 644]], '#454946');
    fill(ctx, '#8b8b78', 1002, 413, 37, 99);
    fill(ctx, '#cec691', 1000, 404, 41, 19);
    shape(ctx, [[995, 405], [1020, 382], [1047, 405]], '#333c43');
    shape(ctx, [[0, 966], [415, 766], [850, 959], [1214, 895], [1920, 1021], [1920, 1080],
        [0, 1080]], '#2c3335');
    label(ctx, 'Illustrative view from shore', 103, 182, 49);
}

export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d'), shot = data.shots[0], {layout, marks} = data.rebuild;
    const base = document.createElement('canvas');
    base.width = W;
    base.height = H;
    (layout === 'slate' ? slate : lookout)(base.getContext('2d'));
    const mist = layout === 'lookout' ? ctx.createRadialGradient(1020, 490, 54, 1020, 490, 447) : null;
    if (mist) {
        mist.addColorStop(0, '#adb8b2');
        mist.addColorStop(.53, '#a3afa9b8');
        mist.addColorStop(1, '#9faaa600');
    }
    window.render = time => {
        const at = Math.max(shot.start_frame, Math.min(shot.end_frame - 1, Math.round(time * data.fps)));
        ctx.drawImage(base, 0, 0);
        if (layout === 'slate' && at >= marks.written) {
            label(ctx, 'Morning weather readings', 531, 590, 55, '#d7dcbe');
            label(ctx, 'Time the lamp was put out', 545, 741, 53, '#d7dcbe');
        }
        if (layout === 'lookout') {
            ctx.save();
            ctx.globalAlpha = .7 * (1 - ease((at - marks.see) / 40));
            fill(ctx, mist, 570, 40, 900, 900);
            ctx.restore();
            if (at >= marks.see) label(ctx, 'Visibility mattered', 1185, 462, 47, '#d0d9cc');
        }
        vignette(ctx, canvas);
        label(ctx, 'ILLUSTRATIVE RECONSTRUCTION', 103, 74, 32);
        const cue = data.hostCues.find(c => at >= c.start_frame && at < c.end_frame);
        if (cue) paintCaption(ctx, cue, at, W);
    };
}
