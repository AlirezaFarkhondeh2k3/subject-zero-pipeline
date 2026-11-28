import {ease, foreground, label, line, shape, surface, vignette} from './documentary_centralia_proof.mjs';
import {fill, setPainter} from './documentary_centralia_sets.mjs';
import {coalHeat, departure, spray} from './documentary_centralia_art.mjs';
import {stepProgress} from './documentary_explanation.mjs';
import {paintCaption} from './landscape_captions.mjs';

const earth = [[0, 340], [375, 321], [800, 352], [1230, 328], [1600, 353], [1920, 330]];
const coal = [[140, 731], [380, 683], [612, 702], [869, 686], [1100, 724],
    [1430, 693], [1760, 716]];

function ground(ctx) {
    fill(ctx, '#434f4e', 0, 0, 1920, 360);
    shape(ctx, [...earth, [1920, 1080], [0, 1080]], '#4e4137');
    for (const [i, y] of [397, 462, 550, 641, 778, 841, 930].entries()) {
        line(ctx, [[0, y + 44], [391, y - 16], [811, y + 18], [1210, y - 24],
            [1604, y + 12], [1920, y - 6]], i % 2 ? '#786452' : '#352e2b', 9);
    }
    line(ctx, earth, '#8b8b70', 9);
    line(ctx, coal, '#242629', 86);
    line(ctx, coal, '#303033', 49);
}

function arrow(ctx, from, to, color, progress) {
    if (progress <= 0) return;
    const [x, y] = to.map((v, i) => from[i] + (v - from[i]) * progress);
    const angle = Math.atan2(y - from[1], x - from[0]);
    line(ctx, [from, [x, y]], color, 9);
    shape(ctx, [[x, y], [x - 31 * Math.cos(angle - .52), y - 31 * Math.sin(angle - .52)],
        [x - 31 * Math.cos(angle + .52), y - 31 * Math.sin(angle + .52)]], color);
}

function diagram(ctx, layout, reveal, action, result) {
    const teal = '#b2d6ca', orange = '#efa86a';
    label(ctx, 'SIMPLIFIED CUTAWAY', 102, 133, 32, teal);
    if (layout === 'mine') {
        line(ctx, [[757, 352], [781, 446], [740, 521], [790, 601], [767, 688]], '#22292b', 19);
        if (reveal) label(ctx, 'Crack in the ground', 820, 445, 44);
        arrow(ctx, [699, 397], [750, 657], teal, action);
        if (action) label(ctx, 'Air moves down', 360, 505, 42, teal);
        if (action) line(ctx, [[765, 688], [765 + 435 * action, 688 + 23 * action]], orange, 14);
        if (result) label(ctx, 'Coal keeps burning', 938, 791, 48, orange);
    } else if (layout === 'pillar') {
        const sag = 59 * result;
        shape(ctx, [[275, 456], [1645, 456], [1645, 573], [1210, 578], [967, 578 + sag],
            [714, 577], [275, 573]], '#8e7861');
        shape(ctx, [[888 + 58 * action, 578 + sag], [1051 - 52 * action, 578 + sag],
            [1110 - 70 * action, 746], [834 + 62 * action, 746]], '#302d2b');
        if (reveal) label(ctx, 'Coal left to support the rock', 1106, 650, 41);
        arrow(ctx, [761, 644], [912, 693], orange, action);
        if (action) label(ctx, 'Fire weakens pillar', 316, 664, 43, orange);
        if (result) label(ctx, 'Rock can sink', 781, 423, 49, teal);
    } else if (layout === 'trench') {
        label(ctx, 'Burning coal', 325, 798, 42, orange);
        line(ctx, [[315, 696], [783, 691]], orange, 16);
        if (reveal) label(ctx, 'Dig across the seam', 995, 275, 45, teal);
        const bottom = 345 + 425 * action;
        shape(ctx, [[899, 341], [1069, 337], [1031, bottom], [921, bottom]], '#22282c');
        if (result) label(ctx, 'Break in the coal', 1082, 775, 47, teal);
    } else {
        if (reveal) {
            line(ctx, [[965, 267], [965, 692]], '#242c30', 28);
            label(ctx, 'Borehole', 1013, 432, 45, teal);
        }
        arrow(ctx, [965, 288], [965, 688], '#d4b58d', action);
        if (action) line(ctx, [[965 - action * 356, 701], [965 + action * 392, 708]], '#a88f73', 42 * action);
        if (result) label(ctx, 'Fill closes this passage', 970, 800, 47, teal);
    }
}

function smoke(ctx, seconds, visible) {
    if (!visible) return;
    for (let i = 0; i < 9; i++) {
        const p = (seconds * .31 + i / 9) % 1;
        ctx.globalAlpha = .42 * (1 - p) * Math.min(1, p * 8);
        ctx.fillStyle = '#d4d1bc';
        ctx.beginPath();
        ctx.ellipse(1226 + 119 * p, 714 - 239 * p, 14 + 57 * p, 9 + 27 * p, -.22, 0, Math.PI * 2);
        ctx.fill();
    }
    ctx.globalAlpha = 1;
}

function shadow(ctx, x, y, scale, look) {
    ctx.fillStyle = '#17202561';
    ctx.beginPath();
    ctx.ellipse(x - 12 * scale * look, y + 3 * scale, 46 * scale, 10 * scale, 0, 0, Math.PI * 2);
    ctx.fill();
}

export function installTreatment(canvas, data, drawActors) {
    const ctx = canvas.getContext('2d');
    const paintSet = setPainter();
    const {layout, marks, labels, turn} = data.rebuild;
    const shot = data.shots[0], clock = data.explanation;
    let plate;
    window.render = time => {
        const frame = Math.min(shot.end_frame - 1, Math.max(shot.start_frame, Math.round(time * data.fps)));
        const seconds = (frame - shot.start_frame) / data.fps;
        const progress = (from, to) => ease(stepProgress(frame, from, to));
        ctx.save();
        if (clock) {
            if (!plate) {
                plate = document.createElement('canvas');
                plate.width = canvas.width;
                plate.height = canvas.height;
                ground(plate.getContext('2d'));
            }
            ctx.drawImage(plate, 0, 0);
            diagram(ctx, layout, frame >= clock.reveal, progress(clock.action, clock.result), frame >= clock.result);
        } else if (layout === 'road' || layout === 'closed') {
            surface(ctx, 0, layout === 'closed');
            foreground(ctx, 960, 1);
            if (layout === 'closed') {
                for (const x of [564, 1230]) {
                    line(ctx, [[x, 581], [x, 769]], '#363538', 22);
                }
                fill(ctx, '#bdb298', 517, 585, 794, 76);
                for (let x = 520; x < 1230; x += 128) {
                    shape(ctx, [[x, 661], [x + 58, 585], [x + 111, 585], [x + 53, 661]], '#a16047');
                }
                label(ctx, 'ROAD CLOSED', 750, 639, 47, '#27292b');
            }
        } else {
            if (layout === 'rim') {
                ctx.translate(-356, -193);
                ctx.scale(1.28, 1.28);
            }
            paintSet(ctx, layout === 'rim' ? 'pit' : layout === 'monitor' ? 'street'
                : turn && frame >= marks[turn.cue] ? turn.set : layout);
            if (layout === 'rim') smoke(ctx, seconds, frame >= marks.smoke);
            if (layout === 'water') spray(ctx, (frame - marks.water) / data.fps);
            if (layout === 'seam' && marks.coal !== undefined) coalHeat(ctx, progress(marks.coal, marks.coal + 24));
            if (layout === 'move' && marks.pulls !== undefined) {
                const carry = Math.min(.51, .22 + .29 * (frame - shot.start_frame) / (marks.pulls - shot.start_frame));
                departure(ctx, carry, progress(marks.pulls, marks.pulls + 35), 0);
            }
            if (layout === 'monitor') {
                line(ctx, [[1265, 781], [1265, 605], [1380, 605]], '#34383a', 32);
                line(ctx, [[1259, 768], [1259, 616], [1369, 616]], '#a4a197', 6);
                fill(ctx, '#433e34', 1207, 773, 124, 22);
            }
        }
        ctx.restore();
        drawActors(frame, (x, y, scale, look) => shadow(ctx, x, y, scale, look));
        vignette(ctx, canvas);
        label(ctx, 'ILLUSTRATIVE RECONSTRUCTION', 102, 77, 29, '#dfd9c7');
        for (const item of labels) {
            if (frame >= marks[item.cue]) label(ctx, item.text, 102, clock ? 206 : 151, 48);
        }
        const caption = data.hostCues.find(c => frame >= c.start_frame && frame < c.end_frame);
        if (caption) paintCaption(ctx, caption, frame, canvas.width);
    };
}
