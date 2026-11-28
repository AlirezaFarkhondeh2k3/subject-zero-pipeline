import {ease, label, line, shape, vignette} from './documentary_centralia_proof.mjs';
import {stepProgress} from './documentary_explanation.mjs';
import {paintCaption} from './landscape_captions.mjs';

const W = 1920, H = 1080;
const rock = '#524d46', foam = '#a1bcaf';

function fill(ctx, color, x, y, w, h) {
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, h);
}

function wash(ctx, stops) {
    const colors = ctx.createLinearGradient(0, 0, 0, H);
    for (const [p, color] of stops) colors.addColorStop(p, color);
    fill(ctx, colors, 0, 0, W, H);
}

function texture(ctx, height, color, density, floor) {
    for (let i = 1; i <= density; i++) {
        const x = i * 148.37 % W, y = floor + i * 83.53 % height;
        line(ctx, [[x, y], [x + 16 + i % 40, y - 3]], color, 2 + i % 4);
    }
}

function lighthouse(ctx, x, y, s, lit) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(s, s);
    if (lit) shape(ctx, [[43, -371], [1340, -516], [1340, -280]], '#d7c89145');
    shape(ctx, [[-45, 0], [-26, -297], [59, -297], [83, 0]], '#ded0b4');
    shape(ctx, [[23, 0], [18, -297], [59, -297], [83, 0]], '#a59d8a');
    fill(ctx, '#3b3b39', -19, -24, 30, 24);
    fill(ctx, '#3b3b39', 25, -233, 12, 29);
    fill(ctx, '#363c3d', -42, -316, 118, 20);
    fill(ctx, lit ? '#e0c67f' : '#465657', -28, -381, 88, 66);
    for (const mullion of [-28, 14, 58]) fill(ctx, '#272f33', mullion, -381, 5, 66);
    shape(ctx, [[-42, -379], [13, -422], [76, -379]], '#303638');
    ctx.restore();
}

function coast(ctx, night = false) {
    wash(ctx, [[0, night ? '#101e30' : '#354953'], [.52, night ? '#4c6165' : '#a2aaa0'], [.53, '#364f58'], [1, '#222d36']]);
    shape(ctx, [[0, 458], [360, 424], [780, 444], [980, 509], [0, 524]], '#788783');
    texture(ctx, 390, '#a4b5ae36', 210, 579);
    shape(ctx, [[141, 857], [513, 662], [812, 510], [1066, 466], [1329, 550],
        [1549, 707], [1920, 838], [1920, 1080], [0, 1080]], night ? '#454948' : '#6a6d5c');
    shape(ctx, [[0, 935], [464, 840], [709, 908], [1004, 736], [1226, 751], [1502, 893],
        [1920, 880], [1920, 1080], [0, 1080]], night ? '#272e31' : rock);
    line(ctx, [[257, 865], [679, 783], [826, 670], [1009, 564], [1084, 478]], '#b7a28e', 15);
    texture(ctx, 135, '#b6ab8538', 140, 924);
    lighthouse(ctx, 1122, 485, .83, night);
}

function lamp(ctx) {
    wash(ctx, [[0, '#263539'], [.68, '#726553'], [1, '#3c3b38']]);
    for (const x of [153, 305, 475, 680, 1294, 1510, 1743]) {
        line(ctx, [[x, 0], [x + 19, 733]], '#352e2a', 9);
    }
    shape(ctx, [[800, 134], [1698, 134], [1698, 566], [800, 566]], '#29363a');
    fill(ctx, '#7c938d', 837, 175, 824, 340);
    line(ctx, [[837, 383], [1661, 383]], '#465f67', 6);
    for (const x of [1038, 1290, 1495]) fill(ctx, '#4a4841', x, 174, 27, 342);
    shape(ctx, [[760, 664], [1665, 664], [1772, 784], [695, 784]], '#8e7457');
    fill(ctx, '#493c32', 695, 784, 1077, 55);
    fill(ctx, '#a08b6e', 1161, 648, 209, 29);
    fill(ctx, '#87958d', 1219, 468, 91, 166);
    for (let y = 481; y < 632; y += 14) line(ctx, [[1222, y], [1307, y]], '#746d52', 3);
    shape(ctx, [[1209, 456], [1262, 408], [1320, 456]], '#726852');
    label(ctx, 'Lamp prepared and unlit', 906, 276, 48, '#d0daca');
    texture(ctx, 218, '#a9966e34', 110, 842);
}

function landings(ctx, westCue) {
    wash(ctx, [[0, '#324b56'], [.63, '#526e73'], [1, '#2d3a49']]);
    texture(ctx, 686, '#91b4ad30', 185, 253);
    shape(ctx, [[453, 723], [695, 432], [937, 340], [1199, 372], [1475, 547], [1441, 739],
        [1031, 850], [653, 807]], '#7e8065');
    line(ctx, [[601, 678], [789, 582], [967, 505], [1203, 552], [1376, 608]], '#c8b38f', 16);
    lighthouse(ctx, 969, 503, .43, false);
    label(ctx, 'East landing', 1411, 515, 54);
    label(ctx, 'Gear in place', 1439, 572, 38, '#cbdccf');
    line(ctx, [[1380, 574], [1356, 609]], '#cbdccf', 9);
    if (westCue) {
        label(ctx, 'West landing', 141, 576, 54);
        label(ctx, 'Damage found', 147, 632, 38, '#ecc791');
        line(ctx, [[448, 641], [601, 678]], '#ecc791', 9);
    }
    label(ctx, 'Illustrative orientation', 108, 210, 43);
}

function west(ctx, data, at) {
    wash(ctx, [[0, '#44575b'], [.55, '#7a8d87'], [1, '#283e47']]);
    shape(ctx, [[847, 1020], [979, 661], [1208, 377], [1554, 303], [1920, 287],
        [1920, 1080], [724, 1080]], rock);
    line(ctx, [[887, 958], [1058, 729], [1193, 650], [1330, 494], [1670, 431]], '#b3a489', 23);
    texture(ctx, 190, '#afc6bc47', 96, 846);
    line(ctx, [[1118, 450], [1118, 698], [982, 688]], '#473f39', 21);
    const progress = stepProgress(at, data.action, data.result);
    if (at >= data.reveal) {
        line(ctx, [[1182, 646], [1247, 607], [1280, 647], [1275, 695]], '#e2b684', 13);
        line(ctx, [[1297, 600], [1369, 561], [1407, 607]], '#e2b684', 13);
        label(ctx, 'Twisted railings', 1267, 528, 46);
    }
    if (at >= data.action) {
        line(ctx, [[1030, 714], [1149, 741]], '#ebc89b', 6);
        ctx.strokeStyle = '#e2b684';
        ctx.lineWidth = 8;
        ctx.beginPath();
        ctx.ellipse(1053, 745, 32, 16, -.2, 0, Math.PI * 2);
        ctx.stroke();
        label(ctx, 'Scattered ropes', 1110, 800, 46);
    }
    ctx.globalAlpha = .5 * Math.sin(progress * Math.PI);
    shape(ctx, [[305, 1006], [670, 823], [886, 701], [969, 528], [980, 770], [1116, 922], [1116, 1056]], foam);
    ctx.globalAlpha = 1;
    if (at >= data.action && at < data.result) label(ctx, 'Possible wave path', 112, 281, 44, foam);
    if (at >= data.result) {
        label(ctx, 'Inquiry’s leading explanation', 111, 281, 49, '#e5c28d');
        label(ctx, 'A large wave swept the landing', 111, 346, 44);
        label(ctx, 'Keepers’ exact fate unknown', 111, 409, 40, foam);
    }
}

function desert(ctx, layout, seconds) {
    wash(ctx, [[0, '#526f7b'], [.55, '#d6bc8d'], [1, '#a48867']]);
    shape(ctx, [[0, 633], [271, 542], [475, 583], [713, 477], [964, 582],
        [1284, 493], [1637, 550], [1920, 488], [1920, 715], [0, 731]], '#8d7d70');
    shape(ctx, [[0, 713], [348, 645], [715, 688], [1185, 629], [1516, 665],
        [1920, 611], [1920, 1080], [0, 1080]], '#b59a76');
    const shore = layout === 'dust' ? 753 : 859;
    shape(ctx, [[0, 645], [703, 625], [1284, 625], [1920, 602], [1920, shore - 48],
        [1393, shore - 26], [789, shore + 28], [0, shore]], '#65858a');
    line(ctx, [[0, shore], [789, shore + 28], [1393, shore - 26], [1920, shore - 48]], '#d6cfab', 8);
    texture(ctx, 150, '#e4d1a257', 223, 900);
    if (layout === 'canal') {
        shape(ctx, [[134, 1028], [320, 808], [1020, 688], [1193, 606], [1295, 606], [1155, 759],
            [575, 885], [539, 1030]], '#756850');
        shape(ctx, [[218, 1028], [365, 842], [1074, 716], [1210, 615], [1265, 616], [1112, 749],
            [505, 868], [440, 1030]], '#6f9da0');
        label(ctx, 'Illustrative irrigation channel', 103, 204, 45);
    }
    if (layout === 'dust') for (let i = 0; i < 9; i++) {
        const q = (seconds * .16 + i / 9) % 1;
        ctx.globalAlpha = .16 * Math.sin(q * Math.PI);
        ctx.fillStyle = '#ead4aa';
        ctx.beginPath();
        ctx.ellipse(830 + 860 * q, 806 - 94 * q, 124 + 173 * q, 14 + 38 * q, -.08, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = 1;
    }
}

function shoreline(ctx, data, at) {
    wash(ctx, [[0, '#4e6b79'], [.47, '#bcaa81'], [1, '#554638']]);
    shape(ctx, [[0, 605], [504, 633], [926, 690], [1397, 760], [1920, 787],
        [1920, 1080], [0, 1080]], '#aa8c65');
    const amount = ease(stepProgress(at, data.action, data.result));
    const x = 307 + 1095 * amount, y = 625 + 135 * amount;
    shape(ctx, [[x, y], [1920, y], [1920, 787], [1397, 760], [926, 690], [x, y]], '#61919a');
    if (at >= data.reveal) {
        label(ctx, 'Less water reaches the sea', 118, 261, 48);
        line(ctx, [[177, 345], [490, 345], [530, 316]], '#b0cfc3', 11);
    }
    if (at >= data.action) label(ctx, 'Shoreline retreats', x - 189, y - 51, 44, '#f0d2a1');
    if (at >= data.result) {
        label(ctx, 'Exposed lakebed', 405, 554, 59, '#efc788');
        line(ctx, [[608, 577], [608, 642]], '#efc788', 7);
    }
}

export function installTreatment(canvas, data, drawActors) {
    const ctx = canvas.getContext('2d'), shot = data.shots[0], layout = data.rebuild.layout;
    const base = document.createElement('canvas');
    base.width = W;
    base.height = H;
    const plate = base.getContext('2d');
    if (layout === 'island' || layout === 'night') coast(plate, layout === 'night');
    if (layout === 'lamp') lamp(plate);
    if (layout === 'lake' || layout === 'canal') desert(plate, layout, 0);
    window.render = time => {
        const at = Math.max(shot.start_frame, Math.min(shot.end_frame - 1, Math.round(time * data.fps)));
        const seconds = (at - shot.start_frame) / data.fps;
        if (layout === 'west_evidence') west(ctx, data.explanation, at);
        else if (layout === 'shore_change') shoreline(ctx, data.explanation, at);
        else if (layout === 'landings_map') landings(ctx, at >= data.rebuild.marks.torn);
        else if (layout === 'dust') desert(ctx, layout, seconds);
        else ctx.drawImage(base, 0, 0);
        drawActors(at, (x, y, scale) => {
            ctx.fillStyle = '#25262570';
            ctx.beginPath();
            ctx.ellipse(x, y + 2, 46 * scale, 11 * scale, 0, 0, Math.PI * 2);
            ctx.fill();
        });
        vignette(ctx, canvas);
        const diagram = data.explanation || layout === 'landings_map';
        label(ctx, diagram ? 'ILLUSTRATIVE DIAGRAM' : 'ILLUSTRATIVE RECONSTRUCTION', 104, 76, 32);
        const cue = data.hostCues.find(c => at >= c.start_frame && at < c.end_frame);
        if (cue) paintCaption(ctx, cue, at, W);
    };
}
