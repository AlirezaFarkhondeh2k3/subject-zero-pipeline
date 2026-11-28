import {departure} from './documentary_centralia_art.mjs';
import {ease, label, line, shape} from './documentary_centralia_proof.mjs';
import {fill, setPainter} from './documentary_centralia_sets.mjs';
import {stepProgress} from './documentary_explanation.mjs';

function portraitSet(ctx, paintSet, exterior) {
    fill(ctx, exterior ? '#505458' : '#46494a', 0, 0, 1080, 1920);
    ctx.save();
    ctx.translate(exterior ? -114 : -94, exterior ? 105 : 185);
    ctx.scale(exterior ? 1.49 : 1.5, exterior ? 1.49 : 1.55);
    paintSet(ctx, exterior ? 'move' : 'room');
    ctx.restore();
}

function belowFloor(ctx, amount) {
    if (!amount) return;
    ctx.save();
    ctx.globalAlpha = amount;
    shape(ctx, [[711, 1326], [932, 1326], [1000, 1392], [651, 1392]], '#27292b');
    line(ctx, [[714, 1326], [932, 1326], [1000, 1392]], '#a38d6c', 7);
    line(ctx, [[738, 1368], [788, 1352], [824, 1360], [876, 1346], [933, 1356]], '#eda668', 7);
    ctx.restore();
}

const fracture = [[257, 1199], [334, 1144], [418, 1136], [493, 1036],
    [600, 1011], [646, 924], [706, 902], [732, 829]];

function gas(ctx, progress, result) {
    fill(ctx, '#3b4446', 0, 0, 1080, 1920);
    fill(ctx, '#594a3e', 0, 645, 1080, 1275);
    for (const [i, y] of [684, 798, 913, 1060, 1190, 1304, 1414, 1567].entries()) {
        line(ctx, [[0, y + 39], [293, y], [624, y + 32], [1080, y - 49]],
            i % 2 ? '#342f2e' : '#766653', 10);
    }
    shape(ctx, [[518, 508], [763, 339], [1009, 508]], '#362f32');
    fill(ctx, '#846f57', 550, 507, 425, 154);
    fill(ctx, '#a2967d', 705, 532, 117, 117);
    line(ctx, [[762, 535], [762, 649]], '#5c5650', 9);
    fill(ctx, '#2f383b', 570, 667, 391, 202);
    line(ctx, [[570, 670], [570, 867], [961, 867], [961, 670]], '#726d61', 12);
    line(ctx, fracture, '#292e30', 21);
    line(ctx, [[105, 1224], [146, 1187], [286, 1169], [376, 1199]], '#252628', 57);
    line(ctx, [[149, 1198], [211, 1188], [264, 1194]], '#e7a66e', 12);
    label(ctx, 'Illustrative gas path', 100, 266, 48, '#b2d6ca');
    label(ctx, 'Burning coal', 84, 1305, 46, '#edb780');
    label(ctx, 'Basement', 648, 765, 46);
    const index = progress * (fracture.length - 1);
    const i = Math.floor(index);
    if (index > 0) {
        const drawn = fracture.slice(0, i + 1);
        if (i < fracture.length - 1) drawn.push(fracture[i].map(
            (n, axis) => n + (fracture[i + 1][axis] - n) * (index - i)));
        line(ctx, drawn, '#b2d6ca', 10);
        const [x, y] = drawn.at(-1);
        shape(ctx, [[x, y - 18], [x - 19, y + 15], [x + 17, y + 21]], '#d3eee1');
        label(ctx, 'Cracks', 180, 1004, 45);
    }
    if (result) label(ctx, 'Gas can reach the basement', 502, 1072, 40, '#b2d6ca');
}

export function installTreatment(canvas, data, drawActors) {
    const ctx = canvas.getContext('2d');
    const paintSet = setPainter();
    const {gas: cues, fire, pull, distance} = data.portrait;
    window.render = time => {
        const frame = Math.min(data.duration_frames - 1, Math.max(0, Math.round(time * data.fps)));
        const shot = data.shots.find(item => frame >= item.start_frame && frame < item.end_frame);
        const exterior = shot.id === 'the_offer' || shot.id === 'one_car';
        const diagram = shot.id === cues.shot && frame >= cues.reveal;
        ctx.save();
        if (diagram) {
            gas(ctx, ease(stepProgress(frame, cues.action, cues.result)), frame >= cues.result);
        } else {
            portraitSet(ctx, paintSet, exterior);
            if (shot.id === 'the_house') belowFloor(ctx, ease(stepProgress(frame, fire, fire + 12)));
            if (exterior) {
                ctx.save();
                ctx.translate(-54, 705);
                ctx.scale(.65, .72);
                departure(ctx, .85, shot.id === 'one_car' ? ease(stepProgress(frame, pull, distance)) : 0, 0);
                ctx.restore();
            }
            if (shot.id === 'room_left') {
                ctx.fillStyle = '#bbb093';
                ctx.beginPath();
                ctx.arc(959, 676, 33, 0, Math.PI * 2);
                ctx.fill();
                line(ctx, [[957, 656], [957, 675], [973, 682]], '#4a4541', 5);
            }
            drawActors(frame, (x, y, scale) => {
                ctx.fillStyle = '#1a1e254d';
                ctx.beginPath();
                ctx.ellipse(x, y + 2, 45 * scale, 10 * scale, 0, 0, Math.PI * 2);
                ctx.fill();
            });
        }
        label(ctx, 'ILLUSTRATIVE RECONSTRUCTION', 68, 120, 32);
        ctx.restore();
    };
}
