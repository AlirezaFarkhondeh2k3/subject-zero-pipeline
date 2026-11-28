import {installTreatment as installArt} from './documentary_centralia_art.mjs';
import {ease, label, line, shape} from './documentary_centralia_proof.mjs';
import {fill} from './documentary_centralia_sets.mjs';
import {stepProgress} from './documentary_explanation.mjs';

const route = [[560, 796], [660, 754], [713, 700], [800, 681], [839, 616],
    [916, 602], [942, 548], [1002, 518], [1058, 484]];
const lengths = route.slice(1).map(([x, y], i) => Math.hypot(x - route[i][0], y - route[i][1]));
const pathLength = lengths.reduce((a, b) => a + b, 0);

function cutaway(ctx) {
    const earth = ctx.createLinearGradient(0, 340, 0, 1080);
    earth.addColorStop(0, '#655646');
    earth.addColorStop(1, '#292623');
    fill(ctx, earth, 0, 341, 1920, 739);
    fill(ctx, '#343f41', 0, 0, 1920, 340);
    for (const [index, y] of [409, 484, 566, 663, 770, 883].entries()) {
        line(ctx, [[0, y + 31], [330, y - 8], [664, y + 23], [994, y + 10],
            [1380, y - 41], [1920, y - 57]], index % 2 ? '#302c28' : '#a08a6a66', 7);
    }

    shape(ctx, [[212, 860], [302, 788], [493, 753], [640, 753], [704, 804],
        [635, 848], [465, 853], [365, 874]], '#1e2426');
    for (const [x, y, scale] of [[396, 816, 1], [445, 807, 1.15], [499, 805, .86], [546, 802, .98]]) {
        shape(ctx, [[x - 25, y + 10], [x - 18, y - 8], [x - 5, y - 14],
            [x + 3, y - 27 * scale], [x + 19, y - 10], [x + 24, y + 9]], '#bf7953');
        line(ctx, [[x - 18, y + 10], [x + 17, y + 8]], '#e3b77d', 4);
    }

    line(ctx, route.slice(1, -1), '#252729', 19);
    line(ctx, route.slice(1, -1), '#97806a', 3);
    fill(ctx, '#252c30', 818, 341, 463, 189);
    fill(ctx, '#535550', 818, 341, 23, 189);
    fill(ctx, '#535550', 1257, 341, 24, 189);
    line(ctx, [[818, 530], [982, 530]], '#535550', 15);
    line(ctx, [[1014, 530], [1281, 530]], '#535550', 15);
    fill(ctx, '#746653', 795, 324, 511, 18);
    line(ctx, [[1177, 501], [1200, 501], [1200, 486], [1223, 486], [1223, 471],
        [1246, 471], [1246, 456], [1271, 456]], '#676357', 6);
    line(ctx, [[811, 327], [811, 117], [1288, 117], [1288, 327]], '#a28d72', 9);
    line(ctx, [[0, 340], [780, 340]], '#858774', 6);
    line(ctx, [[1310, 340], [1920, 340]], '#858774', 6);
}

function traceRoute(ctx, progress) {
    let remaining = progress * pathLength;
    const drawn = [route[0]];
    for (let i = 0; i < lengths.length && remaining > 0; i++) {
        const t = Math.min(1, remaining / lengths[i]);
        const [x, y] = route[i];
        const [nextX, nextY] = route[i + 1];
        drawn.push([x + t * (nextX - x), y + t * (nextY - y)]);
        remaining -= lengths[i];
    }
    if (drawn.length < 2) return;
    line(ctx, drawn, '#18272b', 15);
    line(ctx, drawn, '#b2d6ca', 7);
    const [x, y] = drawn.at(-1);
    const [fromX, fromY] = drawn.at(-2);
    const angle = Math.atan2(y - fromY, x - fromX);
    shape(ctx, [[x, y], [x - 26 * Math.cos(angle - .48), y - 26 * Math.sin(angle - .48)],
        [x - 26 * Math.cos(angle + .48), y - 26 * Math.sin(angle + .48)]], '#d3eee1');
}

export function installTreatment(canvas, data, drawActors) {
    const frames = data.explanation;
    let plate;
    installArt(canvas, data, drawActors, (ctx, shot, frame, paintSet) => {
        if (shot.id !== frames.shot || frame < frames.reveal || frame >= frames.exit) return false;
        if (!plate) {
            plate = document.createElement('canvas');
            plate.width = canvas.width;
            plate.height = canvas.height;
            cutaway(plate.getContext('2d'));
        }
        const reveal = ease(stepProgress(frame, frames.reveal, frames.reveal + 12));
        ctx.drawImage(plate, 0, 0);
        traceRoute(ctx, ease(stepProgress(frame, frames.action, frames.result)));
        label(ctx, 'Illustrative gas path', 1370, 174, 39, '#b2d6ca');
        label(ctx, 'Basement', 1024, 444, 36);
        label(ctx, 'Burning coal', 285, 743, 36, '#efc58e');
        if (frame >= frames.action) label(ctx, 'Cracks in the rock', 348, 645, 38);
        ctx.save();
        ctx.beginPath();
        ctx.rect(818 * reveal, 119 * reveal, 1920 - 1457 * reveal, 1080 - 875 * reveal);
        ctx.clip();
        ctx.translate(812 * reveal, 94 * reveal);
        ctx.scale(1 - .63 * reveal, 1 - .63 * reveal);
        paintSet(ctx, 'window');
        ctx.restore();
        return true;
    });
}
