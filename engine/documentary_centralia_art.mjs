import {ease, shape, line, label, vignette} from './documentary_centralia_proof.mjs';
import {fill, setPainter} from './documentary_centralia_sets.mjs';
import {paintCaption} from './landscape_captions.mjs';

export {coalHeat, departure, spray};

function glow(ctx, x, y, radius, color) {
    const light = ctx.createRadialGradient(x, y, 4, x, y, radius);
    light.addColorStop(0, color);
    light.addColorStop(1, '#271d1900');
    fill(ctx, light, x - radius, y - radius, radius * 2, radius * 2);
}

function smoke(ctx, x, y, seconds, strength) {
    if (!strength) return;
    for (let i = 0; i < 7; i++) {
        const p = (seconds * .32 + i / 7) % 1;
        ctx.globalAlpha = strength * (1 - p) * Math.min(1, p * 8);
        ctx.fillStyle = '#c3c9b8';
        ctx.beginPath();
        ctx.ellipse(x + 98 * p + 10 * Math.sin(p * 6), y - 183 * p,
            12 + 46 * p, 9 + 22 * p, -.24, 0, Math.PI * 2);
        ctx.fill();
    }
    ctx.globalAlpha = 1;
}

function floorReveal(ctx, heat) {
    if (!heat) return;
    ctx.save();
    ctx.globalAlpha = heat;
    shape(ctx, [[923, 830], [1489, 830], [1604, 937], [847, 937]], '#29292b');
    line(ctx, [[923, 830], [1489, 830], [1604, 937]], '#8d7658', 9);
    glow(ctx, 1262, 899, 183, '#e88e4fa5');
    line(ctx, [[1117, 908], [1193, 896], [1249, 901], [1308, 879], [1398, 865]], '#a65a43', 9);
    line(ctx, [[1193, 896], [1249, 901], [1308, 879]], '#ecb478', 4);
    ctx.restore();
}

function coalHeat(ctx, amount) {
    if (!amount) return;
    const vein = [[104, 646], [333, 628], [557, 566], [702, 591], [895, 553],
        [1110, 584], [1383, 535], [1540, 543]];
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, 188 + 1380 * amount, 1080);
    ctx.clip();
    line(ctx, vein, '#b9633828', 62);
    line(ctx, vein, '#d47a3c28', 32);
    line(ctx, vein, '#9d4e38', 12);
    line(ctx, vein, '#e2a26b', 4);
    ctx.restore();
}

function spray(ctx, age) {
    if (age < 0) return;
    for (let i = 0; i < 13; i++) {
        const p = (age * .91 + i / 13) % 1;
        const x = 970 + 420 * p;
        const y = 378 - 146 * p + 448 * p * p;
        line(ctx, [[x, y], [x + 33, y + 25 * p]], i % 2 ? '#adbfbe' : '#d6ddcf', 5);
    }
    smoke(ctx, 1398, 699, age, .45);
}

function departure(ctx, progress, leave, crack) {
    ctx.save();
    ctx.globalAlpha = crack;
    line(ctx, [[157, 948], [310, 856], [441, 866], [535, 803]], '#282d31', 12);
    line(ctx, [[310, 856], [347, 820], [382, 820]], '#303333', 6);
    line(ctx, [[174, 948], [314, 865], [445, 873]], '#968579', 3);
    ctx.restore();
    if (leave > 0) fill(ctx, '#343138', 464, 374, 154, 342);
    const walk = (progress - .22) / .30;
    const travel = ease(walk);
    if (walk < 1 && leave === 0) {
        const x = 531 + 285 * travel;
        const y = 478 + 5 * Math.sin(travel * 56);
        contactShadow(ctx, x + 13, 688, .74, 1);
        ctx.fillStyle = '#2e3032';
        ctx.beginPath();
        ctx.ellipse(x + 13, y + 18, 23, 28, -.19, 0, Math.PI * 2);
        ctx.fill();
        shape(ctx, [[x - 11, y + 43], [x + 32, y + 47], [x + 52, y + 142],
            [x - 25, y + 140]], '#373538');
        for (const d of [-1, 1]) {
            const stride = d * Math.sin(travel * 28) * 23;
            line(ctx, [[x + d * 15, y + 131], [x + d * 18 + stride, y + 206]], '#2c2e31', 19);
            line(ctx, [[x + d * 18 + stride - 5, y + 206],
                [x + d * 18 + stride + 14, y + 206]], '#24272a', 12);
        }
        shape(ctx, [[x + 13, y + 70], [x + 66, y + 66], [x + 84, y + 84],
            [x + 81, y + 127], [x + 14, y + 130]], '#ab895d');
        line(ctx, [[x + 14, y + 87], [x + 83, y + 84]], '#dbc19a', 4);
        line(ctx, [[x - 5, y + 60], [x + 3, y + 103], [x + 42, y + 119]], '#423e3e', 12);
    }
    const x = 785 + 1040 * leave;
    ctx.save();
    ctx.translate(x, 0);
    fill(ctx, '#20242a65', 33, 728, 595, 26);
    fill(ctx, '#282d32', 23, 689, 579, 43);
    fill(ctx, '#8b8070', 0, 511, 430, 194);
    fill(ctx, '#a29681', 12, 522, 407, 12);
    for (const y of [581, 621, 661]) line(ctx, [[13, y], [418, y]], '#635d55', 3);
    shape(ctx, [[430, 565], [527, 565], [567, 626], [609, 642],
        [610, 708], [429, 708]], '#66716b');
    shape(ctx, [[452, 576], [520, 576], [551, 628], [449, 628]], '#9eaaa1');
    line(ctx, [[514, 577], [546, 627]], '#d9d8bd88', 4);
    fill(ctx, '#b9b19a', 485, 646, 30, 5);
    fill(ctx, '#b6a187', 575, 666, 34, 13);
    fill(ctx, '#ac574b', 4, 675, 12, 13);
    for (const offset of [80, 520]) {
        for (const [radius, color] of [[36, '#292c31'], [20, '#51575a'], [10, '#888275']]) {
            ctx.fillStyle = color;
            ctx.beginPath();
            ctx.arc(offset, 727, radius, 0, Math.PI * 2);
            ctx.fill();
        }
    }
    ctx.restore();
}

function contactShadow(ctx, x, y, scale, facing) {
    ctx.fillStyle = '#161c224a';
    ctx.beginPath();
    ctx.ellipse(x - 12 * scale * facing, y + 3 * scale, 49 * scale, 10 * scale, 0, 0, Math.PI * 2);
    ctx.fill();
}

export function installTreatment(canvas, data, drawActors, paintExplanation) {
    const ctx = canvas.getContext('2d');
    const paintSet = setPainter();
    window.render = time => {
        const frame = Math.min(data.duration_frames - 1, Math.max(0, Math.round(time * data.fps)));
        const shot = data.shots.find(s => frame >= s.start_frame && frame < s.end_frame);
        const marks = data.hostMarks[shot.id];
        const seconds = (frame - shot.start_frame) / data.fps;
        const progress = (frame - shot.start_frame) / (shot.end_frame - shot.start_frame - 1);
        const rise = (word, frames = 18) => ease((frame - marks[word]) / frames);
        const set = shot.id === 'work' ? (frame >= marks.clay ? 'clay' : 'water')
            : shot.id === 'lot' && frame < marks.down ? 'room'
            : shot.id === 'window' && frame >= marks.street ? 'block' : shot.id;
        ctx.save();
        ctx.save();
        if (shot.id === 'block' || set === 'window') {
            const zoom = .045 * ease(progress);
            ctx.translate(-canvas.width * zoom / 2, -canvas.height * zoom / 2);
            ctx.scale(1 + zoom, 1 + zoom);
        }
        if (!paintExplanation?.(ctx, shot, frame, paintSet)) paintSet(ctx, set);
        ctx.restore();
        switch (shot.id) {
            case 'room': floorReveal(ctx, rise('fire', 12)); break;
            case 'pit':
                if (marks.spotted !== undefined) smoke(ctx, 1230, 717, seconds, .68 * rise('spotted'));
                break;
            case 'seam': coalHeat(ctx, rise('reached', 47)); break;
            case 'work':
                if (set === 'clay') smoke(ctx, 1514, 757, seconds, .57 * rise('burning', 12));
                else spray(ctx, (frame - marks.water) / data.fps);
                break;
            case 'move': departure(ctx, progress, rise('leave', 42), rise('give', 8)); break;
        }
        drawActors(frame, (x, y, scale, facing) => contactShadow(ctx, x, y, scale, facing));
        vignette(ctx, canvas);
        label(ctx, 'ILLUSTRATIVE RECONSTRUCTION', 102, 77, 29, '#dfd9c7');
        if (shot.id === 'street' && frame >= marks.Centralia) {
            label(ctx, 'Centralia, Pennsylvania', 102, 138, 50);
        }
        if (shot.id === 'pit' && (marks.May === undefined || frame >= marks.May)) {
            label(ctx, 'May 1962', 102, 138, 56);
        }
        const cue = data.hostCues.find(c => frame >= c.start_frame && frame < c.end_frame);
        if (cue) paintCaption(ctx, cue, frame, canvas.width);
        ctx.restore();
    };
}
