import {line, shape} from './documentary_centralia_proof.mjs';

export const W = 1920, H = 1080;

export function box(ctx, color, x, y, w, h) {
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, h);
}

export function oval(ctx, color, x, y, rx, ry) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();
}

function sky(ctx, colors) {
    const gradient = ctx.createLinearGradient(0, 0, 0, 680);
    colors.forEach((color, i) => gradient.addColorStop(i / (colors.length - 1), color));
    box(ctx, gradient, 0, 0, W, H);
    for (let i = 0; i < 25; i++) {
        oval(ctx, '#d9d3bd0c', i * 419 % W, 100 + i * 97 % 400, 70 + i * 41 % 290, 5 + i % 14);
    }
}

function grain(ctx, y, height, count, palette, width = W, left = 0) {
    for (let i = 1; i <= count; i++) {
        const x = left + i * 237.67 % width, top = y + i * 167.29 % height;
        box(ctx, palette[i % palette.length], x, top, 3 + i % 29, 1 + i % 4);
    }
}

function coast(ctx, night) {
    sky(ctx, night ? ['#111f31', '#354958', '#596b69'] : ['#26394b', '#5a767a', '#b0b7a3']);
    shape(ctx, [[0, 540], [170, 486], [326, 498], [472, 460], [701, 535], [880, 563], [0, 627]], '#758785');
    box(ctx, night ? '#263d49' : '#41646d', 0, 568, W, 512);
    grain(ctx, 573, 506, 370, ['#d1ddd136', '#20374565', '#a2c3bc49']);
    shape(ctx, [[616, 927], [726, 732], [862, 648], [1042, 594], [1130, 444], [1268, 443],
        [1466, 598], [1683, 631], [1920, 719], [1920, 1080], [486, 1080]], '#424a43');
    shape(ctx, [[669, 916], [856, 699], [1074, 614], [1150, 466], [1268, 443], [1466, 598],
        [1700, 641], [1847, 714], [1334, 775], [1109, 952]], night ? '#4d5148' : '#767a5d');
    shape(ctx, [[616, 927], [844, 794], [1109, 952], [1334, 775], [1634, 751], [1920, 719],
        [1920, 1080], [486, 1080]], '#353d3a');
    for (let i = 0; i < 20; i++) {
        const x = 650 + i * 69, y = Math.max(815, 1000 - i * 12) + i * 17 % 85;
        line(ctx, [[x - 60, y + 26], [x, y], [x + 105, y - 13]], i % 2 ? '#7f827145' : '#131e265c', 4 + i % 9);
    }
    line(ctx, [[727, 869], [960, 791], [1110, 654], [1152, 585], [1226, 470]], '#beb096', 9);
    for (const [x, y, w] of [[1312, 510, 92], [1420, 545, 65]]) {
        box(ctx, '#a3a092', x, y, w, 53);
        shape(ctx, [[x - 9, y], [x + w / 2, y - 28], [x + w + 8, y]], '#343f43');
        box(ctx, '#41565a', x + 15, y + 14, 20, 16);
    }
    shape(ctx, [[1193, 470], [1208, 253], [1262, 253], [1282, 470]], night ? '#a7a391' : '#d5c9ab');
    shape(ctx, [[1243, 470], [1240, 253], [1262, 253], [1282, 470]], '#9d9d8e');
    box(ctx, '#353f42', 1215, 426, 22, 44);
    box(ctx, '#4b5150', 1201, 244, 72, 15);
    box(ctx, '#283941', 1211, 207, 51, 37);
    for (const x of [1215, 1236, 1258]) box(ctx, '#849590', x, 207, 3, 37);
    shape(ctx, [[1204, 208], [1236, 180], [1269, 208]], '#27363d');
    shape(ctx, [[0, 1050], [202, 956], [306, 986], [469, 967], [554, 1080], [0, 1080]], '#202d34');
}

function lamp(ctx) {
    sky(ctx, ['#1e2c34', '#506063', '#756658']);
    for (let x = 35; x < W; x += 88) line(ctx, [[x, 0], [x + 25, 766]], '#1c272c65', 7);
    box(ctx, '#242e31', 1250, 110, 510, 517);
    box(ctx, '#8aa5a4', 1273, 132, 460, 451);
    shape(ctx, [[1273, 469], [1440, 394], [1587, 431], [1733, 371], [1733, 584], [1273, 584]], '#5d767c');
    line(ctx, [[1499, 130], [1499, 583]], '#34454a', 20);
    line(ctx, [[1273, 344], [1733, 344]], '#34454a', 18);
    shape(ctx, [[1255, 584], [1736, 584], [1770, 624], [1207, 624]], '#ada693');
    shape(ctx, [[0, 762], [W, 734], [W, H], [0, H]], '#49433e');
    for (let x = -420; x < 2400; x += 215) line(ctx, [[960 + (x - 960) / 2, 749], [x, H]], '#282d2f', 6);
    shape(ctx, [[792, 659], [1565, 648], [1661, 735], [693, 740]], '#a58b6b');
    box(ctx, '#523f37', 693, 740, 970, 61);
    for (const x of [750, 1546]) box(ctx, '#4f4037', x, 800, 55, 170);
    grain(ctx, 742, 52, 38, ['#c0a57f40', '#201c1e55'], 943, 706);
    oval(ctx, '#3b3d3a78', 1150, 694, 191, 26);
    box(ctx, '#756a50', 1032, 654, 266, 32);
    box(ctx, '#70694e', 1056, 586, 215, 68);
    box(ctx, '#647773', 1085, 354, 158, 230);
    for (let y = 362; y < 580; y += 19) line(ctx, [[1085, y], [1243, y]], '#a4b2a157', 5);
    for (const x of [1084, 1162, 1243]) box(ctx, '#45483f', x, 350, 8, 234);
    shape(ctx, [[1072, 354], [1111, 308], [1220, 308], [1260, 354]], '#67614c');
    box(ctx, '#333d3f', 1132, 284, 59, 24);
    box(ctx, '#b1a085', 1327, 647, 100, 29);
    box(ctx, '#564941', 1351, 589, 47, 57);
    shape(ctx, [[0, 0], [104, 0], [137, 1079], [0, 1080]], '#222a2f');
}

function basin(ctx, layout) {
    sky(ctx, ['#466778', '#99a4a0', '#dfbe8c']);
    shape(ctx, [[0, 526], [188, 425], [351, 463], [530, 352], [807, 495], [1096, 444], [1384, 377],
        [1567, 454], [1748, 403], [W, 443], [W, 670], [0, 672]], '#888a82');
    shape(ctx, [[0, 617], [355, 538], [524, 564], [848, 521], [1120, 600], [1510, 534], [W, 549],
        [W, H], [0, H]], '#b8a07f');
    const shore = layout === 'lake' ? 790 : 704;
    shape(ctx, [[0, 623], [488, 595], [983, 602], [1435, 569], [W, 560], [W, shore - 11],
        [1400, shore + 19], [770, shore - 38], [0, shore]], '#6d8e93');
    grain(ctx, 634, 50, 120, ['#b7c7bc55', '#446d785a']);
    line(ctx, [[0, shore], [770, shore - 38], [1400, shore + 19], [W, shore - 11]], '#d5d0b0', 7);
    if (layout === 'canal') {
        shape(ctx, [[93, H], [409, 838], [887, 758], [1195, 593], [1303, 587], [1005, 809],
            [651, 882], [476, H]], '#6e6554');
        shape(ctx, [[171, H], [455, 856], [947, 778], [1236, 594], [1270, 593], [985, 794],
            [612, 881], [419, H]], '#82765f');
        line(ctx, [[176, 1048], [457, 846], [912, 771], [1209, 597]], '#c1a984', 9);
    } else {
        for (const [x, y, w] of [[1430, shore + 75, 51], [1510, shore + 62, 62], [1608, shore + 55, 44]]) {
            box(ctx, '#96816e', x, y, w, 32);
            shape(ctx, [[x - 7, y], [x + w / 2, y - 21], [x + w + 7, y]], '#564f49');
            box(ctx, '#3e4746', x + 16, y + 7, 12, 13);
        }
        for (const x of [1384, 1695, 1801]) {
            line(ctx, [[x, shore + 98], [x, shore - 23]], '#504d47', 6);
            line(ctx, [[x - 19, shore - 12], [x + 20, shore - 12]], '#504d47', 4);
        }
        line(ctx, [[1384, shore - 12], [1540, shore + 5], [1695, shore - 12], [1801, shore - 12]], '#60574c', 3);
    }
    grain(ctx, 842, 236, 290, ['#ead8a364', '#67554465', '#98867255']);
    for (let i = 0; i < 31; i++) {
        const x = (i * 163.57) % W, y = 924 + i * 17 % 150;
        line(ctx, [[x - 23, y - 18], [x, y], [x + 36, y - 5], [x + 58, y + 15]], '#79634c72', 3);
    }
}

export function paintSet(ctx, layout) {
    if (layout === 'island' || layout === 'night') coast(ctx, layout === 'night');
    else if (layout === 'lamp') lamp(ctx);
    else basin(ctx, layout);
}
