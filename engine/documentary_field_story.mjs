import {ease, label, line, shape, vignette} from './documentary_centralia_proof.mjs';
import {stepProgress} from './documentary_explanation.mjs';
import {paintCaption} from './landscape_captions.mjs';
import {box, H, oval, paintSet, W} from './documentary_field_art.mjs';

function boat(ctx, [x, y], progress) {
    const b = y + 5 * Math.sin(progress * 31);
    line(ctx, [[x - 291, b + 42], [x - 181, b + 25], [x - 95, b + 27]], '#b8c9bd80', 10);
    for (let i = 0; i < 7; i++) {
        const age = (i / 7 + progress * 1.3) % 1;
        const tail = x - 110 - age * 184;
        line(ctx, [[tail - 20, b + 30 + age * 25], [tail, b + 27 + age * 25]], '#c9dac486', 3);
    }
    shape(ctx, [[x - 143, b], [x + 144, b], [x + 83, b + 46], [x - 87, b + 49]], '#262e34');
    line(ctx, [[x - 127, b + 13], [x + 104, b + 12]], '#9c6554', 6);
    box(ctx, '#c2b69b', x - 50, b - 49, 100, 48);
    box(ctx, '#383c3c', x - 20, b - 83, 27, 35);
    for (const dx of [-40, -4, 32]) box(ctx, '#38494c', x + dx, b - 37, 10, 16);
    line(ctx, [[x + 67, b - 93], [x + 67, b], [x - 77, b - 47]], '#383c3c', 5);
}

function rocket(ctx, [x, y], progress, {from}) {
    boat(ctx, [from[0] - 19, from[1] + 81], 0);
    if (progress <= 0 || progress >= 1) return;
    const glow = Math.sin(progress * Math.PI);
    line(ctx, [from, [x, y]], '#dfbc7a58', 8 * glow + 2);
    oval(ctx, '#f9c78245', x, y, 64 * glow, 64 * glow);
    oval(ctx, '#ffedb7', x, y, 17, 17);
}

function lantern(ctx, [x, y], progress) {
    if (!progress) return;
    ctx.globalAlpha = progress;
    shape(ctx, [[x, y - 11], [W, y - 108], [W, y + 78], [x, y + 11]], '#efca7e37');
    oval(ctx, '#ecc98b57', x, y, 59, 37);
    box(ctx, '#f7dca0', x - 17, y - 13, 34, 27);
    line(ctx, [[x, y - 15], [x, y + 14]], '#736351', 3);
    ctx.globalAlpha = 1;
}

function flow(ctx, _point, progress, {from, via = [], to}) {
    if (!progress) return;
    // The route bends with the banks. Limit the revealed water to the moving front.
    const route = [from, ...via, to];
    const advance = Math.min(1, progress / .72);
    const x = from[0] + (to[0] - from[0]) * advance;
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, advance === 1 ? W : x, H);
    ctx.clip();
    line(ctx, route, '#81b5bc', 37);
    line(ctx, route, '#c0d5c8', 7);
    ctx.restore();
    if (advance === 1) {
        const spread = ease((progress - .72) / .28);
        const [dx, dy] = to;
        const edge = [[dx - 16 * spread, dy + 6], [dx + 141 * spread, dy + 56 * spread],
            [dx + 389 * spread, dy + 58 * spread], [dx + 646 * spread, dy + 34 * spread],
            [dx + 613 * spread, dy - 36 * spread], [dx + 302 * spread, dy - 37 * spread], [dx, dy - 6]];
        shape(ctx, edge, '#6b99a3');
        line(ctx, edge.slice(1, 6), '#b4ccc2', 5);
    }
}

function dust(ctx, [x, y], progress) {
    if (!progress) return;
    for (let i = 0; i < 15; i++) {
        const spread = 25 + (i * 31 % 146) * progress;
        oval(ctx, i % 2 ? '#ead6ad34' : '#edc9a347', x - i * 23 * progress,
            y + (i * 31 % 113 - 50) * progress, spread, 10 + i * 17 % 23);
    }
}

const motions = {boat, rocket, lantern, flow, dust};

function west(ctx, clock, at) {
    box(ctx, '#314955', 0, 0, W, H);
    shape(ctx, [[782, H], [944, 774], [1066, 709], [1224, 506], [1669, 426], [W, 459], [W, H]], '#575952');
    for (let i = 0; i < 12; i++) {
        const y = 668 + i * 31;
        line(ctx, [[915, y + 220], [1293, y + 45], [W, y - 5]], '#99937c40', 9);
    }
    line(ctx, [[864, 974], [1058, 760], [1230, 679], [1340, 551], [1723, 475]], '#b5a88b', 25);
    line(ctx, [[1131, 705], [1131, 547], [1034, 551], [986, 608]], '#3d3c37', 21);
    if (at >= clock.reveal) {
        line(ctx, [[1221, 676], [1221, 586], [1304, 553], [1322, 610], [1378, 566], [1395, 521]], '#efc490', 11);
        label(ctx, 'Bent railing', 1425, 589, 52, '#efc490');
    }
    if (at >= clock.action) {
        for (const [x, y] of [[1022, 781], [1090, 759], [1120, 808]]) {
            oval(ctx, '#eac699', x, y, 33, 15);
            oval(ctx, '#615d4f', x, y, 22, 7);
        }
        label(ctx, 'Coiled ropes', 1180, 817, 49, '#efc490');
    }
    if (at >= clock.result) {
        const rise = ease(stepProgress(at, clock.result, clock.result + 32));
        const crest = [427 + rise * 584, 817 - rise * 121];
        ctx.globalAlpha = .7;
        shape(ctx, [[108, 1010], [325 + rise * 518, 927 - rise * 132], crest,
            [520 + rise * 524, 882 - rise * 139], [574 + rise * 433, 1002 - rise * 96], [449, H]], '#89bab7');
        line(ctx, [[crest[0] - 126, crest[1] + 91], [crest[0] - 40, crest[1] + 12], crest,
            [crest[0] + 62, crest[1] + 51]], '#d4e6d9', 9);
        ctx.globalAlpha = 1;
        label(ctx, 'Possible wave path', 121, 331, 53, '#d1e8d9');
        label(ctx, 'Exact fate unknown', 121, 400, 45);
    }
}

function shore(ctx, clock, at) {
    box(ctx, '#395265', 0, 0, W, H);
    const slope = x => 526 + .135 * x;
    shape(ctx, [[0, slope(0)], [W, slope(W)], [W, H], [0, H]], '#a68966');
    const amount = ease(stepProgress(at, clock.action, clock.result));
    const x = 300 + 945 * amount, y = slope(x);
    shape(ctx, [[x, y], [W, y], [W, slope(W)]], '#78acb4');
    line(ctx, [[x, y], [W, y]], '#b8d3c9', 6);
    if (amount > 0) {
        const old = [300, slope(300)];
        line(ctx, [old, [x, old[1]]], '#a6c3bb56', 5);
        line(ctx, [[old[0], old[1] - 18], [old[0], old[1] + 22]], '#bdd2bf', 6);
    }
    for (let i = 1; i <= 92; i++) {
        const px = i * 83 % W, py = 806 + i * 38 % 207;
        line(ctx, [[px, py], [px + 21, py - 2]], '#66584964', 4);
    }
    if (at >= clock.reveal) label(ctx, 'Less water coming in', 118, 331, 58, '#d1e8d9');
    if (at >= clock.result) {
        label(ctx, 'Dry lakebed', 528, 565, 65, '#f0d3a0');
        line(ctx, [[694, 584], [694, 635]], '#f0d3a0', 7);
    }
}

export function installTreatment(canvas, data, drawActors) {
    const ctx = canvas.getContext('2d'), shot = data.shots[0];
    const {layout, direction} = data.rebuild;
    const {view: [x, y, zoom], move} = direction;
    const diagram = data.explanation;
    const base = document.createElement('canvas');
    base.width = W;
    base.height = H;
    if (!diagram) paintSet(base.getContext('2d'), layout);
    window.render = time => {
        const at = Math.max(shot.start_frame, Math.min(shot.end_frame - 1, Math.round(time * data.fps)));
        if (diagram) (layout === 'west_evidence' ? west : shore)(ctx, diagram, at);
        else {
            ctx.save();
            ctx.translate(W / 2, H / 2);
            ctx.scale(zoom, zoom);
            ctx.translate(-x, -y);
            ctx.drawImage(base, 0, 0);
            if (move) {
                const progress = ease(stepProgress(at, move.start_frame - 1, move.end_frame));
                const point = move.from.map((value, i) => value + (move.to[i] - value) * progress);
                motions[move.kind](ctx, point, progress, move);
            }
            drawActors(at, (ax, ay, scale) => oval(ctx, '#24272975', ax, ay + 2, 46 * scale, 11 * scale));
            ctx.restore();
        }
        vignette(ctx, canvas);
        label(ctx, diagram ? 'ILLUSTRATIVE DIAGRAM' : 'ILLUSTRATIVE RECONSTRUCTION', 104, 76, 32);
        const cue = data.hostCues.find(c => at >= c.start_frame && at < c.end_frame);
        if (cue) paintCaption(ctx, cue, at, W);
    };
}
