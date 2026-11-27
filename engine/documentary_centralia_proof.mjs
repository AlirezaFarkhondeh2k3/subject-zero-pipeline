import {paintCaption} from './landscape_captions.mjs';

export {ease, shape, line, label, surface, underground, foreground, vignette};

const ROAD = [[0, 517], [666, 517], [781, 526], [867, 567], [949, 599], [1028, 578], [1147, 531], [1280, 517], [1920, 517]];
const SMOKE = '#93aaa5';
const ease = p => { const x = Math.max(0, Math.min(1, p)); return x * x * (3 - 2 * x); };

function path(ctx, points) {
    ctx.beginPath();
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
}

function shape(ctx, points, color) {
    path(ctx, points);
    ctx.closePath();
    ctx.fillStyle = color;
    ctx.fill();
}

function line(ctx, points, color, width) {
    path(ctx, points);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
}

function label(ctx, text, x, y, size, color = '#eaf0df') {
    ctx.font = `bold ${size}px Arial`;
    ctx.textAlign = 'left';
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
}

function house(ctx, x, y, width, color) {
    shape(ctx, [[x, y], [x + width, y], [x + width, y - 81], [x, y - 81]], color);
    shape(ctx, [[x - 12, y - 74], [x + width * .53, y - 128], [x + width + 12, y - 74]], '#253535');
    ctx.fillStyle = '#879486';
    ctx.fillRect(x + 18, y - 58, 22, 31);
    ctx.fillRect(x + width - 43, y - 58, 22, 31);
    ctx.fillStyle = '#2d3c38';
    ctx.fillRect(x + width / 2 - 10, y - 56, 20, 56);
}

function surface(ctx, clock, vacant = false) {
    const air = ctx.createLinearGradient(0, 0, 0, 545);
    air.addColorStop(0, '#1c303a');
    air.addColorStop(.84, '#8b9e94');
    air.addColorStop(1, '#a8ad91');
    ctx.fillStyle = air;
    ctx.fillRect(0, 0, 1920, 675);
    shape(ctx, [[0, 400], [295, 325], [487, 356], [740, 302], [1150, 382], [1560, 283],
        [1920, 361], [1920, 557], [0, 557]], '#5d7169');
    shape(ctx, [[0, 463], [347, 405], [671, 463], [981, 422], [1275, 461], [1485, 405],
        [1920, 463], [1920, 574], [0, 574]], '#394c46');
    house(ctx, 435, 492, 162, '#536151');
    if (!vacant) house(ctx, 1325, 500, 174, '#63705c');
    house(ctx, 1537, 498, 121, '#505f51');
    shape(ctx, [...ROAD, [1920, 1080], [0, 1080]], '#28372f');
    shape(ctx, [...ROAD, ...ROAD.slice().reverse().map(([x, y]) => [x, y + 32])], '#4b5050');
    line(ctx, ROAD.map(([x, y]) => [x, y + 3]), '#9c9c86', 4);
    ctx.save();
    ctx.setLineDash([44, 25]);
    line(ctx, ROAD.map(([x, y]) => [x, y + 14]), '#c3aa6a', 5);
    ctx.restore();
    line(ctx, [[847, 562], [862, 577], [852, 580], [878, 606], [867, 611]], '#171e20', 7);
    line(ctx, [[252, 528], [252, 434]], '#293b37', 8);
    shape(ctx, [[198, 391], [307, 391], [307, 449], [198, 449]], '#314f4c');
    label(ctx, 'PA 61', 208, 432, 30);
    ctx.save();
    ctx.globalAlpha = .11;
    for (let i = 0; i < 3; i++) {
        ctx.fillStyle = SMOKE;
        ctx.fillRect(34 + 23 * Math.sin(clock * .45 + i), 304 + 45 * i, 1820, 11);
    }
    ctx.restore();
}

function underground(ctx, amount, time, showLabel) {
    ctx.save();
    ctx.globalAlpha = amount;
    const lower = ROAD.map(([x, y]) => [x, y + 32]);
    shape(ctx, [...lower, [1920, 1080], [0, 1080]], '#342e28');
    shape(ctx, [[0, 710], [405, 670], [735, 729], [1050, 727], [1430, 682], [1920, 709],
        [1920, 861], [1415, 811], [1002, 864], [740, 847], [432, 812], [0, 830]], '#463a30');
    shape(ctx, [[0, 867], [430, 830], [764, 877], [1020, 892], [1468, 840], [1920, 879],
        [1920, 1080], [0, 1080]], '#2b2626');
    const mine = [[475, 806], [661, 770], [758, 785], [882, 777], [1027, 792], [1145, 762], [1360, 765]];
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    line(ctx, [[672, 777], [655, 706], [580, 690], [507, 701]], '#181d20', 32);
    line(ctx, mine, '#171c20', 69);
    line(ctx, [[753, 837], [881, 850], [1012, 842], [1137, 804]], '#181d20', 26);
    const heat = .55 + Math.sin(time * 2.8) * .1;
    ctx.globalAlpha = amount * heat;
    ctx.shadowColor = '#ec8142';
    ctx.shadowBlur = 43;
    line(ctx, [[800, 797], [884, 791], [970, 808], [1030, 806]], '#d7874e', 18);
    ctx.shadowBlur = 0;
    ctx.globalAlpha = amount;
    if (showLabel) {
        line(ctx, [[1032, 802], [1117, 871], [1270, 871]], '#b99871', 3);
        label(ctx, 'MINE FIRE', 1284, 882, 37, '#f7c184');
    }
    ctx.restore();
}

export function cameraAt(frame, marks) {
    const anchors = [
        [0, 866, 491, 1.17],
        [marks.reveal, 936, 534, 1.27],
        [marks.below, 960, 680, 1.40],
        [marks.return, 1040, 675, 1.41],
        [marks.homes, 1080, 508, 1.29],
        [marks.end, 1125, 485, 1.25],
    ];
    const next = anchors.findIndex(([at]) => frame < at);
    if (next < 0) return anchors.at(-1).slice(1);
    const [start, ...from] = anchors[next - 1];
    const [end, ...to] = anchors[next];
    const p = ease((frame - start) / (end - start));
    return from.map((value, i) => value + (to[i] - value) * p);
}

function foreground(ctx, cameraX, alpha) {
    ctx.save();
    ctx.globalAlpha = alpha * .76;
    ctx.translate((cameraX - 960) * -.24, 0);
    for (const [x, height] of [[360, 74], [392, 108], [427, 66], [1530, 89], [1570, 113]]) {
        line(ctx, [[x, 681], [x - 20, 681 - height]], '#16282a', 8);
        line(ctx, [[x - 9, 681 - height * .5], [x + 12, 664 - height * .57]], '#243434', 5);
    }
    ctx.restore();
}

function vignette(ctx, canvas) {
    const edge = ctx.createRadialGradient(960, 545, 290, 960, 545, 1120);
    edge.addColorStop(0, '#090e1300');
    edge.addColorStop(1, '#080d18ac');
    ctx.fillStyle = edge;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
}

export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d');
    const cut = data.shots[1].start_frame;
    window.render = time => {
        const frame = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const clock = frame / data.fps;
        const moves = data.centraliaMotion;
        const view = moves ? cameraAt(frame, moves) : null;
        const ending = moves ? ease((frame - moves.return) / (moves.homes - moves.return)) : 0;
        const amount = ease((frame - cut) / 29) * (1 - ending);
        ctx.save();
        if (view) {
            const [x, y, zoom] = view;
            ctx.fillStyle = '#15212a';
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            ctx.save();
            ctx.translate(canvas.width / 2, canvas.height / 2);
            ctx.scale(zoom, zoom);
            ctx.translate(-x, -y);
        }
        surface(ctx, clock);
        if (amount > 0) underground(ctx, amount, clock, !view || amount > .58);
        if (view) {
            foreground(ctx, view[0], 1 - amount);
            ctx.restore();
            vignette(ctx, canvas);
        }
        label(ctx, 'CENTRALIA, PENNSYLVANIA', 112, 101, 51);
        label(ctx, amount > .02 || (!moves && frame >= cut) ? 'ILLUSTRATIVE MINE CUTAWAY' : 'STYLIZED RECONSTRUCTION',
            116, 147, 29, '#d5ddcc');
        const cue = data.centraliaCues.find(c => frame >= c.start_frame && frame < c.end_frame);
        if (cue) paintCaption(ctx, cue, frame, canvas.width);
        ctx.restore();
    };
}
