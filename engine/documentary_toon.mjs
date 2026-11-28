import {ease, label, line, shape, vignette} from './documentary_centralia_proof.mjs';
import {stepProgress} from './documentary_explanation.mjs';
import {box, oval} from './documentary_field_art.mjs';
import {paintCaption} from './landscape_captions.mjs';

const W = 1920, H = 1080, ink = '#17212d';
const eras = {
    gaslight: ['#172733', '#4c5e63', '#66504b', '#e9ac69'],
    early: ['#202a42', '#546679', '#694c53', '#eab281'],
    postwar: ['#1b3441', '#597371', '#535458', '#dfb784'],
    modern: ['#242c43', '#616c88', '#513d53', '#fac28c'],
};

function gradient(ctx, x, y, x2, y2, colors) {
    const fill = ctx.createLinearGradient(x, y, x2, y2);
    colors.forEach((color, i) => fill.addColorStop(i / (colors.length - 1), color));
    return fill;
}

function glow(ctx, x, y, radius, bright) {
    const light = ctx.createRadialGradient(x, y, 0, x, y, radius);
    light.addColorStop(0, bright);
    light.addColorStop(1, '#ffd5a000');
    box(ctx, light, x - radius, y - radius, radius * 2, radius * 2);
}

function pane(ctx, x, y, w, h, color, lit = false) {
    box(ctx, ink, x - 8, y - 8, w + 16, h + 19);
    box(ctx, color, x, y, w, h);
    shape(ctx, [[x + 2, y + h * .64], [x + w - 4, y + 5], [x + w - 4, y + 24],
        [x + 2, y + h * .80]], lit ? '#ffe3ad67' : '#b4d6ed24');
    box(ctx, '#252d3a', x + w / 2 - 3, y, 6, h);
    box(ctx, '#252d3a', x, y + h * .46, w, 5);
    box(ctx, '#77818a75', x - 10, y + h + 4, w + 20, 6);
}

function streetFeature(ctx, feature, brick, amber) {
    if (!feature) return;
    if (feature === 'fair') {
        for (let i = 0; i < 14; i++) {
            const a = Math.PI / 2 + i * .45;
            const x = 961 + Math.cos(a) * 118, y = 488 + Math.sin(a) * 118;
            line(ctx, [[961, 488], [x, y]], '#543f48', 5);
            oval(ctx, amber, x, y, 9, 9);
        }
        line(ctx, [[867, 669], [961, 488], [1060, 669]], '#323144', 10);
        return;
    }
    if (feature === 'car') {
        shape(ctx, [[968, 718], [1005, 669], [1073, 645], [1183, 645], [1238, 700], [1272, 712],
            [1280, 761], [948, 761]], '#382b3b');
        shape(ctx, [[1029, 689], [1083, 656], [1178, 657], [1214, 692]], '#6d839e');
        for (const x of [996, 1234]) oval(ctx, ink, x, 757, 23, 26);
        line(ctx, [[951, 716], [973, 719]], '#ecc7a0', 9);
        return;
    }
    const shop = feature === 'shop' || feature === 'community';
    const terrace = feature === 'terrace' || feature === 'apartment';
    const rail = feature === 'rail';
    const x = rail ? 928 : 1030;
    const y = terrace ? 320 : 438;
    box(ctx, '#272734', x - 12, y, 288, 666 - y);
    box(ctx, gradient(ctx, x, 0, x + 270, 0, [brick, '#202537']), x, y + 9, 269, 655 - y);
    box(ctx, '#232837', x - 18, y - 12, 298, 22);
    for (let i = 0; i < 5; i++) line(ctx, [[x, y + 34 + i * 37], [x + 270, y + 34 + i * 37]], '#c495842c', 4);
    if (shop || rail) {
        pane(ctx, x + 22, y + 70, 133, 116, '#d8a780', true);
        for (let i = 0; i < 6; i++) box(ctx, '#927b786c', x + 31 + i * 18, y + 149, 10, 28);
        shape(ctx, [[x - 13, y + 45], [x + 270, y + 45], [x + 292, y + 78], [x - 18, y + 78]], '#6e5668');
    } else {
        pane(ctx, x + 36, y + 51, 67, terrace ? 75 : 109, '#54708a');
        pane(ctx, x + 142, y + 52, 64, terrace ? 75 : 109, '#b48669', true);
    }
    const door = x + (terrace ? 115 : 186);
    box(ctx, ink, door - 10, 571, 75, 92);
    box(ctx, '#48586a', door, 579, 55, 82);
    pane(ctx, door + 6, 585, 44, 30, '#d69f76', true);
    for (const wide of [6, 14, 22]) box(ctx, '#252737', door - wide, 660 + wide, 57 + 2 * wide, 7);
    glow(ctx, door + 23, 611, 118, `${amber}53`);
}

function street(ctx, [sky, mist, brick, amber], era, feature) {
    box(ctx, gradient(ctx, 0, 0, 0, 705, [sky, mist]), 0, 0, W, H);
    for (let i = 0; i < 26; i++) {
        const x = (i * 173) % W, height = 80 + i * 53 % 156;
        box(ctx, '#2a3b4d8c', x, 620 - height, 42 + i * 19 % 94, height);
    }
    shape(ctx, [[0, 738], [730, 635], [1167, 635], [1920, 732], [1920, H], [0, H]],
        gradient(ctx, 0, 640, 0, H, ['#6e676b', '#303744', '#1e2835']));
    for (let i = 0; i < 16; i++) {
        const y = 645 + i * i * 1.8;
        line(ctx, [[0, y + 13], [966, y - 5], [W, y + 9]], '#7b819046', 2 + i / 3);
    }
    for (let i = 0; i < 15; i++) {
        const x = i * 148 - 40;
        line(ctx, [[948 + (x - 948) * .11, 646], [x, H]], '#151c2b70', 4);
    }
    for (const side of [0, 1]) {
        ctx.save();
        if (side) { ctx.translate(W, 0); ctx.scale(-1, 1); }
        for (let i = 4; i >= 0; i--) {
            const x = i * 115 - 167, y = 102 + i * 83, width = 380 - i * 53, base = 787 - i * 27;
            box(ctx, ink, x - 10, y - 13, width + 20, base - y + 13);
            box(ctx, gradient(ctx, x, 0, x + width, 0, [brick, '#342f3e']), x, y, width, base - y);
            box(ctx, '#211f31', x - 18, y - 20, width + 29, 31);
            for (let edge = y + 32; edge < base; edge += 27) {
                line(ctx, [[x, edge], [x + width, edge]], '#bd9c8b29', 3);
                for (let seam = x + (edge % 2) * 22; seam < x + width; seam += 60) {
                    line(ctx, [[seam, edge], [seam, edge + 25]], '#17182754', 2);
                }
            }
            for (let level = 0; level < 2; level++) for (let opening = 0; opening < 3; opening++) {
                const sx = x + (opening * .31 + .08) * width;
                const sy = y + 29 + level * (base - y) * .36;
                const lit = (side + i + opening + level) % 4 === 1;
                pane(ctx, sx, sy, width * .17, (base - y) * .16, lit ? amber : '#3c5571', lit);
            }
            box(ctx, ink, x + width * .49, base - 102 + i * 5, width * .22, 102 - i * 5);
            line(ctx, [[x - 16, base + 12], [x + width + 15, base]], '#999092', 7);
        }
        const x = side ? 553 : 693;
        line(ctx, [[x, 762], [x, 393], [x + 22, 370], [x + 72, 372]], ink, 15);
        box(ctx, amber, x + 30, 377, 44, 27);
        box(ctx, ink, x + 23, 370, 58, 8);
        glow(ctx, x + 50, 397, 180, '#ffd7955e');
        ctx.restore();
    }
    if (era === 'modern' || era === 'postwar') {
        shape(ctx, [[1460, 825], [1510, 753], [1574, 726], [1725, 732], [1774, 783], [1840, 799],
            [1843, 856], [1442, 856]], '#242835');
        shape(ctx, [[1557, 751], [1620, 736], [1706, 741], [1742, 781], [1522, 776]], '#7a8da3');
        oval(ctx, ink, 1513, 860, 32, 36);
        oval(ctx, ink, 1779, 860, 32, 36);
    }
    streetFeature(ctx, feature, brick, amber);
    shape(ctx, [[0, 904], [219, 858], [291, H], [0, H]], ink);
    shape(ctx, [[W, 895], [1691, 886], [1629, H], [W, H]], ink);
}

function room(ctx, [sky, mist, wood, amber], court) {
    box(ctx, gradient(ctx, 0, 0, W, H, [sky, wood, '#2a2637']), 0, 0, W, H);
    for (let x = 65; x < W; x += 188) {
        box(ctx, '#171b299c', x, 0, 9, 690);
        box(ctx, '#d3a1743f', x + 9, 0, 4, 690);
    }
    for (const x of [423, 1225]) {
        pane(ctx, x, 103, 282, 383, mist);
        line(ctx, [[x - 12, 500], [x + 299, 500]], '#222535', 22);
        shape(ctx, [[x + 3, 480], [x + 280, 480], [x + 614, 880], [x + 191, 858]], '#adcae124');
    }
    shape(ctx, [[0, 695], [W, 695], [W, H], [0, H]],
        gradient(ctx, 0, 675, 0, H, ['#655253', '#3c3646', '#292939']));
    for (let x = -600; x < W + 720; x += 201) line(ctx, [[960 + (x - 960) * .45, 695], [x, H]], '#292532b3', 7);
    if (court) {
        box(ctx, '#252b37', 469, 424, 982, 260);
        box(ctx, '#86654f', 452, 421, 1015, 31);
        for (let x = 490; x < 1420; x += 151) {
            box(ctx, '#48393b', x, 469, 132, 149);
            box(ctx, '#a981592e', x + 9, 479, 113, 128);
            box(ctx, '#3a333c', x + 18, 488, 94, 111);
        }
        for (const [x, y] of [[0, 823], [1325, 804], [16, 974], [1467, 979]]) {
            box(ctx, '#322833', x, y, 520, 84);
            box(ctx, '#755848', x, y, 520, 17);
        }
    } else {
        for (const x of [116, 777, 1514]) {
            box(ctx, '#27232e', x, 235, 319, 482);
            for (let shelf = 0; shelf < 4; shelf++) {
                const top = 252 + shelf * 105;
                for (let i = 0; i < 13; i++) {
                    const tall = 38 + i * 23 % 34;
                    box(ctx, ['#745657', '#af875c', '#556c72', '#79617b'][i % 4], x + 16 + i * 21, top + 76 - tall, 15, tall);
                    box(ctx, '#e5c39173', x + 18 + i * 21, top + 85 - tall, 11, 4);
                }
                box(ctx, '#926f57', x, top + 77, 319, 10);
            }
        }
        box(ctx, '#3c3039', 1191, 681, 512, 62);
        box(ctx, '#9b7658', 1170, 665, 548, 23);
        line(ctx, [[1486, 665], [1486, 508], [1435, 488]], '#222533', 13);
        shape(ctx, [[1400, 478], [1477, 478], [1497, 525], [1375, 525]], '#5e6f58');
        glow(ctx, 1437, 534, 195, `${amber}75`);
    }
    glow(ctx, 955, 145, 300, '#ffd3a23d');
}

function desk(ctx, colors) {
    const [sky, , wood, amber] = colors;
    box(ctx, gradient(ctx, 0, 0, W, H, [sky, wood, '#221f2b']), 0, 0, W, H);
    for (let i = 0; i < 18; i++) {
        const y = i * 67;
        line(ctx, [[0, y - 29], [850, y], [W, y + 24]], '#d2a97d27', 4);
        line(ctx, [[0, y - 24], [920, y + 6], [W, y + 33]], '#120d2060', 3);
    }
    for (let i = 0; i < 186; i++) {
        const x = i * 209.77 % W, y = i * 127.65 % H;
        box(ctx, '#d3a48617', x, y, 13 + i % 69, 2);
    }
    oval(ctx, '#251d29', 1257, 275, 71, 35);
    oval(ctx, '#867573', 1257, 266, 59, 25);
    box(ctx, '#302b34', 1246, 122, 18, 147);
    shape(ctx, [[1215, 126], [1295, 126], [1328, 187], [1179, 187]], '#475e51');
    line(ctx, [[1179, 187], [1328, 187]], amber, 8);
    glow(ctx, 1138, 385, 485, `${amber}5a`);
}

function sheet(ctx, x, y, w, h, color, heading) {
    box(ctx, '#1b172778', x + 9, y + 11, w, h);
    box(ctx, color, x, y, w, h);
    if (heading) label(ctx, heading, x + 22, y + 49, Math.min(27, (w - 50) / (heading.length * .58)), '#39354a');
    for (let i = 0; i < 8; i++) {
        const row = y + 69 + i * 14;
        if (row < y + h - 8) box(ctx, '#52414b45', x + 23, row, Math.max(6, w - 54 - (i * 38 % 83)), 3);
    }
}

function evidenceObject(ctx, type, progress) {
    if (!type || !progress) return;
    ctx.save();
    ctx.translate(167 + 57 * progress, 126);
    ctx.rotate(.12);
    if (type === 'letter') {
        box(ctx, '#372b37a0', -41, -7, 120, 68);
        box(ctx, '#c29b78', -46, -16, 122, 70);
        line(ctx, [[-44, -14], [16, 25], [71, -14]], '#795762', 4);
        oval(ctx, '#884b4f', 14, 25, 13, 12);
    } else if (type === 'camera') {
        box(ctx, '#2d2c3a', -49, -30, 127, 71);
        box(ctx, '#6b6a77', -49, -31, 127, 20);
        box(ctx, '#353440', -28, -45, 31, 15);
        oval(ctx, '#8492ab', 22, 6, 34, 30);
        oval(ctx, '#304258', 22, 6, 24, 21);
        oval(ctx, '#afcfdf8c', 14, 0, 12, 7);
    } else if (type === 'tickets' || type === 'receipt') {
        sheet(ctx, -40, -38, 118, 99, '#ebcf96', type === 'tickets' ? 'RAIL' : 'FILM');
        if (type === 'receipt') {
            oval(ctx, '#775339', 64, 46, 22, 16);
            oval(ctx, '#b99767', 64, 41, 17, 9);
        }
    } else {
        box(ctx, '#352d3db0', -37, -6, 118, 58);
        box(ctx, '#7a86a0', -44, -12, 118, 58);
        box(ctx, '#c3b3ab', -35, -8, 95, 12);
    }
    ctx.restore();
}

function evidence(ctx, {subject, detail, object}, clock, at) {
    const open = ease(stepProgress(at, clock.reveal - 1, clock.reveal + 15));
    const compare = ease(stepProgress(at, clock.action - 1, clock.action + 15));
    const focus = ease(stepProgress(at, clock.result - 1, clock.result + 13));
    ctx.save();
    ctx.translate(955, 536);
    ctx.rotate(-.076);
    box(ctx, '#1a122487', -236, -123, 490, 304);
    box(ctx, '#241d2b', -242, -132, 485, 302);
    box(ctx, '#987256', -243, -144, 474, 298);
    box(ctx, '#b2936a', -245, -173, 166, 47);
    if (open) sheet(ctx, -193 - 35 * compare, -87 - 91 * open, 330, 251, '#e7d0a6', subject);
    if (compare) sheet(ctx, -29 + 35 * compare, -15 + 38 * compare, 281, 201, '#d4bd9f', detail);
    if (focus) {
        ctx.globalAlpha = focus;
        line(ctx, [[27, 79], [222, 79]], '#b4584e', 6);
        ctx.globalAlpha = 1;
    }
    evidenceObject(ctx, object, focus);
    ctx.restore();
}

export function installTreatment(canvas, data, drawActors) {
    const ctx = canvas.getContext('2d'), shot = data.shots[0];
    const {layout, toon} = data.rebuild;
    const colors = eras[toon.era];
    const portrait = canvas.height > canvas.width;
    const insert = layout === 'desk';
    const plate = document.createElement('canvas');
    plate.width = W;
    plate.height = H;
    const base = plate.getContext('2d');
    if (layout === 'street') street(base, colors, toon.era, toon.feature);
    else if (insert) desk(base, colors);
    else room(base, colors, layout === 'court');
    window.render = time => {
        const at = Math.max(shot.start_frame, Math.min(shot.end_frame - 1, Math.round(time * data.fps)));
        const tick = (at - shot.start_frame) / data.fps;
        const scale = Math.max(canvas.width / W, canvas.height / H) * (insert && !portrait ? 1.22 : 1);
        ctx.save();
        ctx.translate((canvas.width - W * scale) / 2, (canvas.height - H * scale) / 2);
        ctx.scale(scale, scale);
        ctx.drawImage(plate, 0, 0);
        if (insert) evidence(ctx, toon, data.explanation, at);
        else if (layout === 'street') {
            for (let i = 0; i < 127; i++) {
                const x = (i * 211.7 + tick * 52) % W, y = (i * 183.1 + tick * 460) % H;
                line(ctx, [[x, y], [x + 5, y + 17 + i % 13]], '#acc1d428', 2);
            }
        } else {
            for (let i = 0; i < 17; i++) {
                const x = 731 + (i * 51 + tick * 9) % 434, y = 320 + (i * 87 + tick * 12) % 490;
                oval(ctx, '#f5d49b44', x, y, 1 + i % 3, 1 + i % 3);
            }
        }
        ctx.restore();
        drawActors(at, (x, y, s) => {
            oval(ctx, '#0e102988', x + 9 * s, y + 8, 57 * s, 11 * s);
            oval(ctx, '#141b2db7', x, y + 3, 40 * s, 6 * s);
        });
        vignette(ctx, canvas);
        label(ctx, 'ILLUSTRATIVE RECONSTRUCTION', portrait ? 58 : 98, portrait ? 110 : 72, 29);
        if (layout === 'street') label(ctx, toon.subject, portrait ? 58 : 98, portrait ? 221 : 157, portrait ? 48 : 53);
        const cue = data.hostCues.find(c => at >= c.start_frame && at < c.end_frame);
        if (cue && portrait) {
            ctx.save();
            ctx.translate(0, 1005);
            ctx.scale(.66, .66);
            paintCaption(ctx, cue, at, canvas.width / .66);
            ctx.restore();
        } else if (cue) paintCaption(ctx, cue, at, canvas.width);
    };
}
