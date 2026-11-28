import {ease, label, line, shape, surface} from './documentary_centralia_proof.mjs';
import {stepProgress} from './documentary_explanation.mjs';

const W = 1080, H = 1920;

function roadPlate(ctx, repaired) {
    ctx.fillStyle = '#2b3938';
    ctx.fillRect(0, 0, W, H);
    if (repaired) {
        ctx.fillStyle = '#596461';
        ctx.fillRect(0, 0, W, 1388);
        shape(ctx, [[0, 1058], [440, 1011], [988, 1041], [1080, 1026], [1080, 1341],
            [0, 1388]], '#4e5354');
        line(ctx, [[0, 1206], [418, 1154], [989, 1182], [1080, 1168]], '#d7bd80', 12);
        label(ctx, '1983  •  Road stabilization', 92, 376, 57, '#e7cea3');
    } else {
        ctx.save();
        ctx.translate(-530, 577);
        ctx.scale(1.16, 1.16);
        surface(ctx, 0);
        ctx.restore();
    }
}

function support(ctx, clock, at) {
    const burn = ease(stepProgress(at, clock.action, clock.result));
    const drop = 89 * ease(stepProgress(at, clock.result - 1, clock.result + 19));
    ctx.fillStyle = '#333943';
    ctx.fillRect(0, 0, W, H);
    shape(ctx, [[0, 642], [405, 644], [575, 648 + drop], [825, 642], [W, 640],
        [W, 1370], [0, 1370]], '#685745');
    for (const y of [760, 816, 1240, 1310]) {
        line(ctx, [[0, y], [455, y + 18], [721, y - 13], [W, y]], '#a08668', 7);
    }
    shape(ctx, [[94, 943], [W, 899], [W, 1187], [94, 1187]], '#272b2c');
    shape(ctx, [[209, 939], [325, 934], [352, 1187], [179, 1187]], '#444343');
    shape(ctx, [[533 + 34 * burn, 927 + drop], [683 - 35 * burn, 920 + drop],
        [738 - 49 * burn, 1187], [485 + 52 * burn, 1187]], '#4c4440');
    line(ctx, [[0, 627], [409, 625], [575, 629 + drop], [822, 622], [1080, 622]], '#697075', 34);
    line(ctx, [[0, 626], [409, 624], [575, 628 + drop], [822, 621], [1080, 621]], '#d5bd7e', 6);
    if (at >= clock.reveal) label(ctx, 'Coal pillars hold up the rock', 94, 362, 52, '#e5d9b4');
    if (at >= clock.action) {
        line(ctx, [[491, 1146], [575, 1121], [647, 1142], [753, 1110]], '#e39155', 14);
        label(ctx, 'Fire weakens a pillar', 407, 1280, 45, '#e5ad77');
    }
    if (at >= clock.result) {
        label(ctx, 'Surface can sink', 466, 493, 55, '#d4e3d6');
        line(ctx, [[576, 517], [576, 591]], '#c8dccc', 10);
        shape(ctx, [[552, 580], [600, 580], [576, 609]], '#c8dccc');
    }
    line(ctx, [[52, 1338], [52, 237], [1028, 237], [1028, 1338], [52, 1338]], '#262d32', 28);
}

export function installTreatment(canvas, data, drawActors) {
    const ctx = canvas.getContext('2d'), clock = data.portrait.support;
    const base = document.createElement('canvas');
    base.width = W;
    base.height = H;
    roadPlate(base.getContext('2d'), false);
    const repair = document.createElement('canvas');
    repair.width = W;
    repair.height = H;
    roadPlate(repair.getContext('2d'), true);
    window.render = time => {
        const at = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const shot = data.shots.find(s => at >= s.start_frame && at < s.end_frame);
        if (shot.id === clock.shot) support(ctx, clock, at);
        else {
            ctx.drawImage(shot.id === 'one_repair' ? repair : base, 0, 0);
            if (shot.id === 'road_closes') {
                ctx.fillStyle = '#b69264';
                ctx.fillRect(158, 1166, 759, 87);
                label(ctx, 'ROAD CLOSED', 347, 1230, 54, '#292f30');
            }
            drawActors(at, (x, y, scale) => {
                ctx.fillStyle = '#1a20265c';
                ctx.beginPath();
                ctx.ellipse(x, y + 2, 44 * scale, 10 * scale, 0, 0, Math.PI * 2);
                ctx.fill();
            });
        }
        label(ctx, shot.id === clock.shot ? 'ILLUSTRATIVE SECTION' : 'ILLUSTRATIVE RECONSTRUCTION',
            65, 125, 31);
    };
}
