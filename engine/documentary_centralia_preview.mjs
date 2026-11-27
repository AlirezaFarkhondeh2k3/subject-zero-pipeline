import {ease, shape, line, label, surface, underground, foreground, vignette, cameraAt} from './documentary_centralia_proof.mjs';
import {paintCaption} from './landscape_captions.mjs';

const records = {
    road_rewind: [['1983', 'ROAD STABILIZATION'], ['1962', 'FIRST FIRE REPORT']],
    fire_origin: [['MAY 1962', 'FIRE REPORTED IN A SURFACE PIT'], ['ORIGIN', 'EXACT IGNITION UNCERTAIN']],
    fire_limit: [['1962–1978', 'FIRE CONTROL EFFORTS'], ['RESULT', 'LIMITED CONTROL']],
    control_measure: [['1979–1982', 'AFFECTED PROPERTIES ACQUIRED'], ['PENNSYLVANIA', 'AIR QUALITY MONITORING']],
    control_estimate: [['1983 FEDERAL ESTIMATE', '$663 MILLION'], ['PURPOSE', 'EXTINGUISH THE MINE FIRE']],
    choice_funding: [['1984 CONGRESSIONAL GRANT', '$42 MILLION'], ['PURPOSE', 'VOLUNTARY RELOCATION']],
    choice_meaning: [['1983 ESTIMATE', 'EXTINGUISH THE FIRE'], ['1984 GRANT', 'ACQUIRE PROPERTIES AND RELOCATE']],
    choice_remain: [['1984', 'VOLUNTARY ACQUISITION'], ['1992', 'CONDEMNATION BEGINS']],
    leaving_policy: [['FIRE RESPONSE', 'EXCAVATION, TRENCHES, MONITORING'], ['RESIDENT RESPONSE', 'BUYOUTS, RELOCATION, CONDEMNATION']],
};

function record(ctx, id, p, focus) {
    const rows = records[id];
    for (const [i, [key, value]] of rows.entries()) {
        const x = 232 + i * 84;
        const y = 294 + i * 241;
        const open = ease((p - i * .25) * 4);
        ctx.save();
        ctx.globalAlpha = .40 + .60 * open;
        ctx.translate(-50 * (1 - open), 0);
        ctx.fillStyle = '#172d34';
        ctx.fillRect(x, y, 1340, 185);
        ctx.fillStyle = i ? '#a47758' : '#80b5ab';
        ctx.fillRect(x, y, 9, 185);
        label(ctx, key, x + 42, y + 65, 37, '#add0bc');
        label(ctx, value, x + 42, y + 139, 58, focus && i === 1 ? '#f4c489' : '#e8ebdb');
        ctx.restore();
    }
}

function timelineMotion(shot, frame, focus) {
    const p = (frame - shot.start_frame) / (shot.end_frame - shot.start_frame - 1);
    const at = Math.max(.1, Math.min(.9, (focus - shot.start_frame) / (shot.end_frame - shot.start_frame)));
    return {p, reveal: ease((p - at) / Math.min(.26, 1 - at))};
}

function worksite(ctx, id, p, reveal) {
    if (id === 'control_scale') {
        line(ctx, [[701, 615], [701, 668], [1208, 668], [1208, 615]], '#dfb483', 7);
        label(ctx, 'HIGHWAY WORK', 812, 732, 33);
    } else if (id === 'fire_access') {
        underground(ctx, .95, p * 15, false);
        line(ctx, [[619, 518], [619, 729 + 58 * reveal]], '#d4c3a1', 9);
        label(ctx, 'ILLUSTRATIVE BOREHOLE', 208, 738, 34, '#e3c397');
    } else {
        shape(ctx, [[422, 546], [503, 515], [679, 523], [710, 553], [416, 565]], '#6f6559');
        line(ctx, [[472, 554], [557, 536], [668, 543]], '#baab91', 7);
        label(ctx, 'SURFACE TREATMENT', 208, 667, 34);
    }
}

function undergroundEvidence(ctx, id, p, reveal, amount = .97) {
    underground(ctx, amount, p * 16, false);
    ctx.save();
    ctx.globalAlpha = amount * (.55 + .45 * reveal);
    switch (id) {
        case 'fire_support':
        case 'road_link':
            for (const x of [800, 960, 1110]) {
                shape(ctx, [[x - 35, 759], [x + 29, 748], [x + 52, 810], [x - 35, 821]], '#615749');
                line(ctx, [[x, 666], [x, 740]], '#b38c61', 5);
            }
            label(ctx, 'COAL LEFT FOR SUPPORT', 1203, 853, 31);
            break;
        case 'fire_methods':
            line(ctx, [[410, 556], [455, 691], [534, 707]], '#b99871', 7);
            line(ctx, [[1163, 621], [1163, 764]], '#b99871', 8);
            line(ctx, [[1504, 543], [1504, 787]], '#b99871', 7);
            label(ctx, 'EXCAVATE', 271, 747, 32);
            label(ctx, 'FILL', 1104, 853, 32);
            label(ctx, 'ISOLATE', 1442, 848, 32);
            break;
        case 'fire_connections':
            ctx.setLineDash([12, 15]);
            ctx.lineDashOffset = p * -114;
            line(ctx, [[509, 555], [586, 650], [730, 742], [873, 777]], '#abc1b7', 6);
            ctx.lineDashOffset = 0;
            break;
        case 'control_two_hazards':
            line(ctx, [[952, 613], [952, 712]], '#ddaa73', 6);
            ctx.setLineDash([15, 10]);
            line(ctx, [[1210, 794], [1341, 681], [1396, 547]], '#a8beb8', 6);
            break;
    }
    ctx.restore();
}

function streetDetail(ctx, id, p, reveal) {
    if (id === 'control_pipes') {
        for (const x of [426, 526]) {
            line(ctx, [[x, 578], [x, 473], [x + 25, 460]], '#adb3a4', 12);
        }
        label(ctx, 'MONITORING', 345, 674, 31);
        label(ctx, 'VENTING', 582, 674, 31);
    } else if (id === 'control_invisible') {
        ctx.save();
        ctx.globalAlpha = reveal;
        ctx.strokeStyle = '#b8c7af';
        ctx.lineWidth = 4;
        ctx.strokeRect(1325, 555, 174, 95);
        ctx.restore();
    } else if (id === 'choice_homes') {
        const x = 1270 - p * 455;
        shape(ctx, [[x, 556], [x + 148, 556], [x + 181, 585], [x + 181, 611], [x, 611]], '#6c796b');
        for (const offset of [27, 148]) {
            ctx.beginPath();
            ctx.arc(x + offset, 609, 12, 0, Math.PI * 2);
            ctx.fillStyle = '#20292a';
            ctx.fill();
        }
    }
}

function landscape(ctx, canvas, shot, stage, frame, fps, marks) {
    const clock = frame / fps;
    const {p, reveal} = timelineMotion(shot, frame, fps, stage.focus);
    const opening = shot.id === 'road_reveal';
    const below = stage.layout === 'cutaway';
    const leaving = shot.id === 'leaving_view';
    const returnToStreet = ease((p - .57) / .43);
    const hold = ['fire_decision', 'leaving_payoff'].includes(shot.id) ? ease(p / .72) : ease(p);
    const pipeView = ['control_pipes', 'fire_access'].includes(shot.id);
    const defaultZoom = shot.id === 'control_scale' ? 1.42 - .24 * hold : 1.16 + .18 * hold + (below ? .10 * reveal : 0);
    const target = pipeView ? 880 - 50 * hold : 880 + 230 * hold;
    const safeX = Math.max(960 / defaultZoom, Math.min(1920 - 960 / defaultZoom, target));
    const view = opening ? cameraAt(frame, marks) : [safeX,
        below ? 560 + 113 * reveal - (leaving ? 148 * returnToStreet : 0) : 484 + 35 * hold, defaultZoom];
    const [x, y, zoom] = view;
    ctx.save();
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.scale(zoom, zoom);
    ctx.translate(-x, -y);
    const vacant = shot.id === 'leaving_payoff' || (['leaving_lots', 'choice_many'].includes(shot.id) && reveal > .5);
    surface(ctx, clock, vacant);
    if (opening) {
        const amount = ease((frame - marks.reveal) / 29) * (1 - ease((frame - marks.return) / (marks.homes - marks.return)));
        if (amount > 0) underground(ctx, amount, clock, amount > .58);
        foreground(ctx, x, 1 - amount);
    } else if (below) {
        if (leaving) underground(ctx, 1 - returnToStreet, clock, false);
        else undergroundEvidence(ctx, shot.id, p, reveal);
    } else if (stage.layout === 'worksite') worksite(ctx, shot.id, p, reveal);
    else if (stage.layout === 'terrain') {
        shape(ctx, [[350, 530], [532, 509], [742, 532], [911, 579], [638, 636], [438, 596]], '#3e352b');
        line(ctx, [[435, 562], [537, 547], [714, 563], [821, 588]], '#857258', 5);
        label(ctx, 'SURFACE MINE PIT', 318, 691, 35);
    } else if (stage.layout === 'street') streetDetail(ctx, shot.id, p, reveal);
    if (shot.id === 'road_link' && reveal > 0) undergroundEvidence(ctx, shot.id, p, reveal, reveal);
    if (shot.id === 'control_road' || shot.id === 'leaving_closure') {
        const top = [[742, 532], [850, 570], [949, 601], [1029, 579], [1150, 536]];
        ctx.save();
        ctx.globalAlpha = reveal;
        line(ctx, top, '#b7a383', 13);
        if (shot.id === 'leaving_closure') {
            line(ctx, [[748, 479], [748, 542]], '#342d24', 9);
            line(ctx, [[938, 478], [938, 598]], '#342d24', 9);
            line(ctx, [[737, 485], [948, 484]], '#d29854', 24);
        }
        ctx.restore();
    }
    ctx.restore();
    vignette(ctx, canvas);
}

export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d');
    window.render = time => {
        const frame = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const shot = data.shots.find(item => frame >= item.start_frame && frame < item.end_frame);
        const stage = data.centraliaVisuals[shot.id];
        const motion = timelineMotion(shot, frame, stage.focus);
        ctx.save();
        ctx.fillStyle = '#15212a';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        if (stage.layout === 'record') record(ctx, shot.id, motion.p, motion.reveal);
        else landscape(ctx, canvas, shot, stage, frame, data.fps, data.centraliaMotion);
        label(ctx, 'CENTRALIA, PENNSYLVANIA', 112, 96, 49);
        label(ctx, stage.layout === 'record' ? 'DOCUMENTED TIMELINE' : 'ILLUSTRATIVE RECONSTRUCTION',
            116, 143, 28, '#d5ddcc');
        const cue = data.centraliaCues.find(item => frame >= item.start_frame && frame < item.end_frame);
        if (cue) paintCaption(ctx, cue, frame, canvas.width);
        ctx.restore();
    };
}
