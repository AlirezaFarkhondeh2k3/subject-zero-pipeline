import {ease, label, line, shape, vignette} from './documentary_centralia_proof.mjs';
import {box, oval} from './documentary_field_art.mjs';
import {paintCaption} from './landscape_captions.mjs';

function gradient(ctx, y, low, high) {
    const fill = ctx.createLinearGradient(0, 0, 0, y);
    fill.addColorStop(0, low);
    fill.addColorStop(1, high);
    return fill;
}

function land(ctx, height, portrait, feature) {
    box(ctx, gradient(ctx, height, '#121d31', '#60757a'), 0, 0, 1000, height);
    oval(ctx, '#d8d5b4', portrait ? 785 : 166, height * .16, 27, 27);
    for (let layer = 0; layer < 3; layer++) {
        const ridge = [];
        for (let i = 0; i <= 13; i++) {
            const x = i * 84 - 25;
            const y = height * (.30 + layer * .10 + .11 * Math.cos(i * .83 + layer * 1.6));
            ridge.push([x, y + (i % 3) * 15]);
        }
        shape(ctx, [...ridge, [1067, height], [-25, height]],
            ['#516370', '#384f55', '#263d42'][layer]);
        line(ctx, ridge, ['#75888a', '#567176', '#496269'][layer], 2);
    }
    for (let i = 0; i < 145; i++) {
        const x = i * 181.37 % 1000, y = height * .55 + i * 37.31 % (height * .45);
        line(ctx, [[x, y], [x + 9 + i % 37, y - 5]], i % 2 ? '#6a78773b' : '#0e253b59', 2);
    }
    if (feature === 'gorge') {
        for (let i = 0; i < 17; i++) {
            const x = (portrait ? 698 : 799) + i % 5 * 30 + 10 * Math.sin(i);
            const y = height * .73 + Math.floor(i / 5) * 25;
            box(ctx, '#8a8e82', x, y, 24, 16);
            shape(ctx, [[x - 3, y], [x + 11, y - 10], [x + 28, y]], '#4c353a');
            box(ctx, '#f5bf7a', x + 9, y + 5, 5, 6);
        }
    }
}

function reservoir(ctx, p, height, tick, entry, rise, cross) {
    const {wall, crest, basin, rockX, rockY, tail} = p;
    shape(ctx, [[0, basin], [wall - 10, basin - 6], [wall + 8, basin + 73],
        [wall - 65, basin + 112], [0, basin + 67]], gradient(ctx, height, '#52a5a4', '#224e65'));
    for (let i = 0; i < 22; i++) {
        const x = (i * 101 + tick * 15) % (wall - 40);
        const y = basin + (i * 13 % 64);
        line(ctx, [[x, y], [Math.min(wall - 12, x + 45), y - 2]], '#a9e0cd53', 2);
    }
    const x = rockX + entry * (wall * .58 - rockX);
    const y = rockY + entry * (basin + 24 - rockY);
    shape(ctx, [[x - 165, y + 2], [x - 120, y - 89], [x - 74, y - 122], [x + 16, y - 82],
        [x + 113, y - 4], [x + 60, y + 38], [x - 88, y + 59]], '#8f684f');
    shape(ctx, [[x - 153, y + 5], [x - 74, y - 122], [x - 12, y - 80], [x - 43, y - 24],
        [x - 91, y + 39]], '#bea17e');
    line(ctx, [[x - 123, y - 14], [x - 58, y - 51], [x + 25, y - 10]], '#684e45', 5);
    if (rise > 0) {
        const peak = basin - (basin - crest + 24) * rise;
        shape(ctx, [[x + 42, basin + 8], [wall - 144, basin - 14], [wall - 91, peak + 34],
            [wall - 36, peak], [wall - 6, peak + 13], [wall - 6, basin + 35]], '#70c6bd');
        line(ctx, [[wall - 144, basin - 14], [wall - 91, peak + 34], [wall - 36, peak],
            [wall - 6, peak + 13]], '#c8f5da', 5);
    }
    // The wall stays in the same coordinates throughout the sequence.
    shape(ctx, [[wall - 15, crest], [wall + 29, crest + 5], [wall + 45, basin + 77],
        [wall + 8, basin + 116], [wall - 29, basin + 85]], '#bac0b1');
    shape(ctx, [[wall + 7, crest + 10], [wall + 29, crest + 5], [wall + 45, basin + 77],
        [wall + 8, basin + 116]], '#737d7e');
    line(ctx, [[wall - 15, crest], [wall + 29, crest + 5]], '#eee2c4', 7);
    if (cross > 0) {
        const route = [[wall - 38, crest - 12], [wall + 19, crest - 15], [wall + 51, crest + 12],
            [wall + 70, basin - 15], [wall + 101, basin + 49], [tail[0], tail[1]]];
        const distance = cross * (route.length - 1), point = Math.floor(distance);
        const next = route[Math.min(point + 1, route.length - 1)];
        const tip = route[point].map((value, index) => value + (next[index] - value) * (distance - point));
        const stream = [...route.slice(0, point + 1), tip];
        line(ctx, stream, '#398c99', 24);
        line(ctx, stream, '#a7edd5', 11);
        line(ctx, stream.map(([a, b]) => [a, b - 4]), '#e0f9df', 3);
    }
}

export function installTreatment(canvas, data, drawActors) {
    const ctx = canvas.getContext('2d'), shot = data.shots[0];
    const {feature, subject, detail} = data.rebuild.toon;
    const portrait = canvas.height > canvas.width;
    const scale = canvas.width / 1000, height = canvas.height / scale;
    const geometry = portrait
        ? {wall: 527, crest: 780, basin: 930, rockX: 280, rockY: 495, tail: [820, 1360]}
        : {wall: 642, crest: 276, basin: 350, rockX: 241, rockY: 185, tail: [950, 456]};
    const plate = document.createElement('canvas');
    plate.width = canvas.width;
    plate.height = canvas.height;
    const background = plate.getContext('2d');
    background.scale(scale, scale);
    land(background, height, portrait, feature);
    const phase = (at, mark, frames) => ease(Math.max(0, Math.min(1, (at - mark + 1) / frames)));
    window.render = time => {
        const at = Math.max(shot.start_frame, Math.min(shot.end_frame - 1, Math.round(time * data.fps)));
        const tick = (at - shot.start_frame) / data.fps;
        const marks = data.explanation;
        ctx.drawImage(plate, 0, 0);
        ctx.save();
        ctx.scale(scale, scale);
        const spill = feature === 'spill';
        const route = feature === 'reservoir' || feature === 'gorge';
        reservoir(ctx, geometry, height, tick,
            spill ? 1 : marks && route ? phase(at, marks.reveal, 13) : 0,
            spill ? 1 : marks && route ? phase(at, marks.action, 13) : 0,
            spill ? 1 : marks && route ? phase(at, marks.result, 12) : 0);
        if (feature === 'slope') {
            const {rockX, rockY} = geometry;
            const shift = marks ? phase(at, marks.action, 14) : 0;
            const toe = [[rockX - 135, rockY - 40], [rockX - 36, rockY - 75],
                [rockX + 32, rockY - 24], [rockX + 151, rockY + 110]];
            if (marks && at >= marks.reveal) line(ctx, toe, '#eed7aa', 5);
            if (shift) line(ctx, toe.map(([x, y]) => [x + 42 * shift, y + 55 * shift]), '#df9874', 10);
            if (marks && at >= marks.result) {
                label(ctx, 'EARLIER', rockX - 142, rockY - 94, 22, '#efd7a7');
                label(ctx, 'LATER', rockX + 106, rockY + 140, 22, '#f8ab89');
            }
        }
        ctx.restore();
        drawActors(at, (x, y, s) => oval(ctx, '#111c29a3', x, y, s * 50, s * 9));
        vignette(ctx, canvas);
        label(ctx, marks ? 'SIMPLIFIED MECHANISM' : 'ILLUSTRATIVE RECONSTRUCTION',
            portrait ? 57 : 98, portrait ? 115 : 72, 29);
        label(ctx, subject, portrait ? 57 : 98, portrait ? 211 : 153, portrait ? 49 : 54);
        if (detail) label(ctx, detail, portrait ? 59 : 100, portrait ? 260 : 200, 28, '#f0c090');
        const cue = data.hostCues.find(c => at >= c.start_frame && at < c.end_frame);
        if (cue && portrait) paintCaption(ctx, cue, at, canvas.width, {maxWidth: 865, baseline: 1661});
        else if (cue) paintCaption(ctx, cue, at, canvas.width);
    };
}
