import {shape, line} from './documentary_centralia_proof.mjs';

const WIDTH = 1920;
const HEIGHT = 1080;

export function fill(ctx, color, x, y, width, height) {
    ctx.fillStyle = color;
    ctx.fillRect(x, y, width, height);
}

function wash(ctx, top, bottom, height = HEIGHT) {
    const gradient = ctx.createLinearGradient(0, 0, 0, height);
    gradient.addColorStop(0, top);
    gradient.addColorStop(1, bottom);
    fill(ctx, gradient, 0, 0, WIDTH, HEIGHT);
}

function ellipse(ctx, color, x, y, rx, ry) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();
}

// A fixed sequence gives each surface stable marks under random frame seeks.
function grains(count, draw) {
    let seed = 91283;
    const next = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
    for (let i = 0; i < count; i++) draw(next(), next(), next());
}

function ridge(ctx, x, y, width, height, color) {
    const crest = [[0, .78], [.13, .46], [.25, .53], [.38, .17], [.51, .05],
        [.65, .37], [.77, .2], [.91, .44], [1, .53]];
    const points = crest.map(([u, v]) => [x + u * width, y + v * height]);
    shape(ctx, [...points, [x + width, HEIGHT], [x, HEIGHT]], color);
}

function trees(ctx, y, width, height, color) {
    grains(90, (u, v, n) => {
        const x = u * WIDTH;
        const ground = y + v * 37;
        const h = height * (.42 + n * .58);
        shape(ctx, [[x - width, ground], [x - 4, ground - h * .6], [x + 2, ground - h],
            [x + width * .65, ground - h * .48], [x + width, ground]], color);
    });
}

function valley(ctx, dusk = false) {
    wash(ctx, dusk ? '#253444' : '#455d64', dusk ? '#a98577' : '#d6c5a3', 700);
    ridge(ctx, 0, 400, WIDTH, 235, dusk ? '#665f67' : '#87948a');
    ridge(ctx, 0, 475, WIDTH, 198, dusk ? '#4c5359' : '#67776c');
    trees(ctx, 613, 27, 91, dusk ? '#3e4b4c' : '#566a5b');
}

function siding(ctx, color, x, y, width, height, step) {
    fill(ctx, color, x, y, width, height);
    for (let row = y + step; row < y + height; row += step) {
        fill(ctx, '#14192138', x, row, width, 3);
        fill(ctx, '#e3bf9422', x, row - 2, width, 2);
    }
}

function windowFrame(ctx, x, y, w, h, glass, trim) {
    fill(ctx, '#22282b', x - 7, y - 6, w + 18, h + 19);
    fill(ctx, trim, x, y, w, h);
    fill(ctx, glass, x + 7, y + 7, w - 14, h - 14);
    shape(ctx, [[x + 8, y + 8], [x + w - 10, y + 8], [x + 8, y + h * .64]], '#e2e4cb30');
    fill(ctx, trim, x + w / 2 - 3, y + 5, 6, h - 10);
    fill(ctx, trim, x + 5, y + h / 2, w - 10, 6);
    fill(ctx, trim, x - 8, y + h, w + 16, 8);
}

function stairs(ctx) {
    shape(ctx, [[1038, 704], [1381, 704], [1411, 734], [1014, 734]], '#a69a81');
    fill(ctx, '#5b5b50', 1014, 733, 397, 18);
    shape(ctx, [[1014, 750], [1411, 750], [1445, 771], [990, 771]], '#87836f');
    fill(ctx, '#5b554c', 990, 770, 455, 20);
    line(ctx, [[1072, 755], [1112, 765], [1106, 779]], '#514e44', 3);
    line(ctx, [[1342, 727], [1331, 740], [1353, 746]], '#514e44', 3);
}

function room(ctx) {
    valley(ctx);
    fill(ctx, '#64705a', 0, 641, WIDTH, 240);
    shape(ctx, [[1149, 635], [1297, 635], [1436, 740], [1029, 740]], '#93866e');
    fill(ctx, '#454949', 0, 0, 1038, 718);
    fill(ctx, '#494c4a', 1038, 0, 882, 252);
    fill(ctx, '#333c40', 1392, 245, 528, 473);
    for (let x = 24; x < 1020; x += 47) {
        fill(ctx, '#b1a17a16', x, 152, 12, 534);
        fill(ctx, '#171e252c', x + 12, 152, 2, 534);
    }
    fill(ctx, '#3a3632', 0, 682, 1038, 30);
    siding(ctx, '#49514d', 1402, 541, 518, 175, 32);
    fill(ctx, '#302d2b', 994, 236, 437, 22);
    fill(ctx, '#625649', 993, 251, 45, 482);
    fill(ctx, '#594d40', 1381, 251, 43, 480);
    fill(ctx, '#a29576', 1040, 706, 341, 14);
    windowFrame(ctx, 147, 297, 235, 207, '#8ea19a', '#9d8a6d');
    shape(ctx, [[126, 278], [171, 278], [151, 456], [168, 546], [114, 547]], '#817a63');
    shape(ctx, [[366, 277], [408, 277], [421, 551], [362, 548], [381, 459]], '#736c59');
    fill(ctx, '#504334', 520, 300, 90, 118);
    fill(ctx, '#b3a78e', 527, 307, 76, 104);
    fill(ctx, '#667570', 541, 323, 48, 68);
    shape(ctx, [[539, 392], [556, 348], [569, 377], [588, 356], [591, 391]], '#434d49');
    fill(ctx, '#494139', 655, 603, 242, 86);
    fill(ctx, '#77624e', 664, 600, 222, 57);
    fill(ctx, '#b49e7e', 673, 612, 205, 6);
    fill(ctx, '#3d3832', 687, 653, 16, 74);
    fill(ctx, '#3d3832', 850, 653, 16, 74);
    fill(ctx, '#857861', 810, 534, 8, 68);
    shape(ctx, [[794, 481], [838, 481], [854, 543], [777, 543]], '#c6a77a');
    shape(ctx, [[0, 716], [WIDTH, 716], [WIDTH, HEIGHT], [0, HEIGHT]], '#685848');
    for (let x = -110; x < 2160; x += 97) {
        line(ctx, [[x, 716], [1195 + (x - 1195) * 1.65, HEIGHT]], '#493f36', 3);
    }
    grains(270, (u, v, n) => {
        const x = u * WIDTH;
        const y = 727 + 353 * v;
        line(ctx, [[x, y], [x + (x - 1195) * .018, y + 6 + 14 * n]], '#b9a18328', 2);
    });
    shape(ctx, [[1040, 719], [1380, 719], [1520, 932], [1012, 952]], '#dbc58e26');
    shape(ctx, [[0, 798], [196, 764], [394, 801], [435, 900], [0, 938]], '#302a2b');
    line(ctx, [[0, 815], [194, 783], [380, 815], [403, 880]], '#a07d534f', 4);
    fill(ctx, '#302a2a', 0, 643, 112, 211);
    shape(ctx, [[0, 632], [91, 640], [116, 679], [0, 692]], '#514743');
}

function lot(ctx) {
    valley(ctx);
    shape(ctx, [[0, 696], [725, 649], [1230, 655], [1920, 706], [1920, 1080], [0, 1080]], '#555d4d');
    shape(ctx, [[1044, 786], [1370, 786], [1496, 1080], [1000, 1080]], '#686859');
    grains(250, (u, v, n) => {
        const x = u * WIDTH;
        const y = 694 + v * 386;
        if (x > 1014 && x < 1415) return;
        line(ctx, [[x, y], [x + (n - .5) * 27, y - 5 - 22 * n]], n > .6 ? '#928565' : '#394639', 2 + n * 2);
    });
    stairs(ctx);
    for (const [x, y, w] of [[760, 754, 28], [838, 773, 13], [1510, 787, 40], [1290, 846, 22]]) {
        shape(ctx, [[x, y], [x + w * .63, y - 9], [x + w, y + 3], [x, y + 6]], '#343c36');
    }
}

function house(ctx, x, y, scale, wall, roof, lit = false) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(scale, scale);
    shape(ctx, [[14, 0], [485, 0], [533, 29], [55, 48]], '#1b252950');
    shape(ctx, [[359, -275], [469, -218], [469, -14], [359, 0]], '#39403e');
    siding(ctx, wall, 0, -292, 360, 292, 20);
    fill(ctx, '#473f3d', 273, -381, 45, 99);
    fill(ctx, '#272e32', 267, -388, 57, 10);
    shape(ctx, [[-29, -281], [153, -416], [352, -312], [475, -224], [363, -264]], roof);
    line(ctx, [[-29, -281], [151, -403], [361, -281], [474, -222]], '#b6a28b65', 8);
    windowFrame(ctx, 33, -242, 75, 84, lit ? '#d4ab76' : '#87978d', '#aa9d87');
    windowFrame(ctx, 248, -248, 66, 87, lit ? '#ad8b67' : '#667877', '#a09481');
    fill(ctx, '#292f32', 146, -168, 79, 156);
    fill(ctx, '#574638', 152, -162, 67, 150);
    fill(ctx, lit ? '#d6b180' : '#788780', 162, -151, 46, 56);
    fill(ctx, '#aaa08a', 209, -76, 7, 9);
    fill(ctx, '#766f61', 127, -14, 132, 15);
    fill(ctx, '#474940', 111, 0, 165, 14);
    ctx.restore();
}

function street(ctx) {
    valley(ctx);
    house(ctx, 1199, 620, .29, '#797c68', '#4c5450');
    house(ctx, 1326, 634, .42, '#8a7b67', '#505653');
    house(ctx, 1480, 656, .58, '#827965', '#4a4c49');
    house(ctx, 1668, 685, .76, '#6a746c', '#3c4545');
    shape(ctx, [[0, 721], [1920, 675], [1920, 1080], [0, 1080]], '#626356');
    shape(ctx, [[0, 840], [1920, 720], [1920, 1080], [0, 1080]], '#474c4b');
    line(ctx, [[0, 834], [1920, 716]], '#b1a28a', 9);
    line(ctx, [[0, 908], [1920, 736]], '#282e34', 5);
    grains(280, (u, v, n) => {
        const x = u * WIDTH, y = 844 + 236 * v;
        fill(ctx, n > .56 ? '#8a88703f' : '#252e333e', x, y, 4 + n * 14, 2 + n * 3);
    });
    line(ctx, [[252, 1080], [708, 986]], '#b7a986', 10);
    line(ctx, [[992, 931], [1245, 881]], '#b7a986', 7);
    house(ctx, 118, 745, 1.06, '#8a806c', '#494742');
    line(ctx, [[468, 743], [780, 707], [821, 696]], '#d1c0a4', 8);
    for (const [x, y] of [[469, 738], [545, 731], [620, 722], [695, 714], [769, 705]]) {
        line(ctx, [[x, y + 29], [x, y - 24]], '#a29881', 8);
    }
    line(ctx, [[1412, 751], [1401, 297]], '#3d3e39', 18);
    line(ctx, [[1353, 350], [1463, 337]], '#403d39', 9);
    ctx.strokeStyle = '#444946';
    ctx.lineWidth = 4;
    for (const y of [325, 348]) {
        ctx.beginPath();
        ctx.moveTo(0, y - 72);
        ctx.quadraticCurveTo(860, y + 104, 1403, y);
        ctx.quadraticCurveTo(1660, y + 26, 1920, y - 49);
        ctx.stroke();
    }
    line(ctx, [[1060, 768], [1067, 726], [1027, 704], [1008, 719]], '#393d37', 5);
}

function stoop(ctx) {
    wash(ctx, '#b4b8a9', '#747a65');
    fill(ctx, '#686952', 0, 717, WIDTH, 363);
    house(ctx, 1515, 728, .9, '#797c70', '#464d49');
    house(ctx, 450, 786, 3.12, '#8a806c', '#494742');
    shape(ctx, [[869, 785], [1221, 785], [1345, 1080], [723, 1080]], '#928675');
    shape(ctx, [[815, 812], [1228, 812], [1258, 849], [791, 849]], '#a79b84');
    fill(ctx, '#59574e', 791, 848, 467, 16);
    shape(ctx, [[791, 863], [1258, 863], [1290, 900], [756, 900]], '#948873');
    fill(ctx, '#5e5a4e', 756, 900, 534, 20);
    line(ctx, [[991, 854], [1017, 878], [996, 901]], '#716858', 4);
    grains(130, (u, v, n) => fill(ctx, '#c5b3952e', 730 + u * 612, 929 + v * 151, 2 + n * 10, 2));
}

function block(ctx) {
    valley(ctx);
    shape(ctx, [[0, 731], [1920, 621], [1920, 1080], [0, 1080]], '#676c5a');
    shape(ctx, [[0, 858], [1920, 699], [1920, 1080], [0, 1080]], '#494e4b');
    line(ctx, [[0, 853], [1920, 699]], '#b0a38c', 9);
    house(ctx, 1560, 659, .63, '#797d71', '#454c49');
    house(ctx, 1202, 682, .79, '#927e6a', '#50504b');
    house(ctx, 778, 707, .99, '#7e8272', '#414a46');
    house(ctx, 242, 741, 1.23, '#8a806c', '#494742');
    for (const [x, y, w] of [[430, 746, 93], [930, 711, 72], [1325, 686, 57], [1665, 664, 43]]) {
        shape(ctx, [[x, y], [x + w, y], [x + w + 30, y + 65], [x - 27, y + 68]], '#9b917d');
    }
    line(ctx, [[0, 1007], [1920, 794]], '#363f3f', 6);
}

function crop(ctx, draw, x, y, zoom) {
    ctx.save();
    ctx.scale(zoom, zoom);
    ctx.translate(-x, -y);
    draw(ctx);
    ctx.restore();
}

function pit(ctx) {
    valley(ctx);
    shape(ctx, [[0, 642], [678, 544], [1110, 526], [1920, 612], [1920, 1080], [0, 1080]], '#736e54');
    for (const [x, y, h] of [[1090, 553, 54], [1152, 561, 34], [1226, 541, 58], [1308, 560, 31],
        [1378, 546, 48], [1470, 572, 31], [1550, 579, 46]]) {
        shape(ctx, [[x, y], [x + 38, y - 2], [x + 34, y - h + 7], [x + 23, y - h],
            [x + 9, y - h + 2], [x + 3, y - h + 9]], '#a39d86');
        line(ctx, [[x + 37, y], [x + 34, y - h + 7]], '#4f574e', 5);
    }
    const cuts = [
        [[[541, 686], [917, 555], [1432, 587], [1751, 689], [1481, 822], [917, 845]], '#3b3831'],
        [[[642, 701], [951, 596], [1418, 606], [1681, 689], [1461, 790], [954, 812]], '#8f795a'],
        [[[742, 704], [985, 635], [1380, 644], [1572, 715], [1432, 768], [969, 788]], '#554539'],
        [[[916, 728], [1050, 684], [1394, 680], [1500, 727], [1343, 756], [1013, 767]], '#352e2b'],
    ];
    for (const [points, color] of cuts) shape(ctx, points, color);
    for (const [i, y] of [652, 680, 710].entries()) {
        line(ctx, [[553 + i * 31, y + 26], [916, y - 81], [1138, y - 63]], '#b1986d72', 5);
    }
    shape(ctx, [[0, 749], [386, 721], [613, 745], [774, 862], [1018, 1080], [0, 1080]], '#454d41');
    grains(130, (u, v, n) => {
        const x = u * WIDTH, y = 843 + 237 * v;
        line(ctx, [[x, y], [x + n * 10 - 5, y - 9 - 29 * n]], n > .58 ? '#8e835e' : '#303a35', 2 + 3 * n);
    });
}

function seam(ctx) {
    wash(ctx, '#2b2a2c', '#3e3029');
    shape(ctx, [[0, 317], [339, 389], [645, 424], [921, 458], [1149, 437],
        [1506, 333], [1920, 258], [1920, 778], [1527, 708], [1131, 692],
        [921, 638], [626, 676], [307, 711], [0, 808]], '#11191c');
    for (let i = 0; i < 7; i++) {
        const y = i * 44;
        line(ctx, [[0, y + 19], [282, y + 37], [587, y + 109], [920, y + 126],
            [1220, y + 79], [1520, y + 64], [1920, y + 1]], i % 2 ? '#54473d' : '#171e22', 8);
    }
    const portal = [[-96, 294, 887, 386], [330, 364, 752, 370], [601, 419, 682, 287],
        [774, 452, 653, 197], [882, 473, 632, 122]];
    for (const [x, top, bottom, width] of portal) {
        const post = (bottom - top) * .105;
        const timber = [[x, bottom], [x + post, top], [x + width, top + 12],
            [x + width + post, bottom - 23]];
        line(ctx, timber, '#100f13', post + 12);
        line(ctx, timber, '#655043', post);
        line(ctx, timber.map(([u, v]) => [u - post * .22, v]), '#9b7b5855', 3);
    }
    shape(ctx, [[0, 839], [466, 732], [882, 623], [1014, 627], [1209, 725], [1586, 768],
        [1920, 887], [1920, 1080], [0, 1080]], '#292728');
    for (let i = 0; i < 12; i++) {
        const depth = (i / 11) ** 2;
        const y = 635 + 384 * depth;
        line(ctx, [[927 - depth * 667, y], [1053 + depth * 155, y + depth * 16]], '#514539', 3 + depth * 19);
    }
    line(ctx, [[283, 1054], [956, 628]], '#807465', 9);
    line(ctx, [[1114, 1080], [1010, 628]], '#665e55', 9);
    grains(190, (u, v, n) => {
        const x = u * WIDTH, y = 782 + 298 * v;
        shape(ctx, [[x, y], [x + 4 + n * 20, y - 4 - n * 6], [x + 9 + n * 26, y + 4]], '#a58b702d');
    });
}

function work(ctx, clay) {
    wash(ctx, clay ? '#465759' : '#6f7770', clay ? '#a99b82' : '#c5b292', 565);
    ridge(ctx, 0, 368, WIDTH, 322, clay ? '#5e665d' : '#706f5e');
    trees(ctx, 550, 27, 130, clay ? '#454e49' : '#575e4d');
    shape(ctx, [[0, 556], [450, 494], [865, 573], [1440, 509], [1920, 570],
        [1920, 1080], [0, 1080]], clay ? '#51453b' : '#5e5245');
    for (const [i, y] of [660, 710, 845, 958].entries()) {
        line(ctx, [[0, y + 28], [412, y - 35], [890, y + 29], [1438, y - 79], [1920, y - 42]],
            i % 2 ? '#392e2b' : '#aa94725c', 9);
    }
    grains(260, (u, v, n) => {
        const x = u * WIDTH, y = 596 + 484 * v;
        shape(ctx, [[x, y], [x + n * 14, y - 5], [x + 7 + n * 21, y + 3]], '#ba9a6e57');
    });
    if (clay) {
        shape(ctx, [[343, 709], [779, 579], [1336, 580], [1622, 734], [1484, 803],
            [823, 849]], '#80614a');
        shape(ctx, [[343, 709], [779, 579], [1336, 580], [1622, 734], [849, 802]], '#ad8462');
        for (let i = 0; i < 5; i++) {
            line(ctx, [[492 + i * 103, 718 + i * 13], [888 + i * 76, 605], [976 + i * 82, 602]], '#815e49', 6);
        }
        line(ctx, [[1345, 779], [1447, 752], [1502, 760], [1570, 738]], '#423732', 7);
    } else {
        ellipse(ctx, '#829296', 1398, 700, 138, 21);
        ellipse(ctx, '#47595a', 1403, 704, 97, 12);
        for (const [x, shift] of [[426, 0], [628, -23]]) {
            shape(ctx, [[x - 97, 0], [x + 56, 0], [x + 18, 621 + shift], [x - 88, 650 + shift]], '#444d4d');
            line(ctx, [[x - 74, 231], [x - 54, 482], [x - 76, 609 + shift]], '#6f7470', 7);
            shape(ctx, [[x - 84, 594 + shift], [x + 27, 594 + shift], [x + 54, 649 + shift],
                [x + 112, 665 + shift], [x + 118, 703 + shift], [x - 117, 711 + shift]], '#262c2c');
            line(ctx, [[x - 110, 702 + shift], [x + 118, 694 + shift]], '#b095704d', 8);
        }
        const hose = [[0, 783], [229, 793], [462, 816], [725, 765], [965, 381]];
        line(ctx, hose, '#292a27', 28);
        line(ctx, hose.map(([x, y]) => [x, y - 6]), '#948467', 8);
        line(ctx, [[938, 421], [973, 367]], '#b1a18a', 23);
    }
}

function move(ctx) {
    valley(ctx, true);
    house(ctx, 1538, 680, .54, '#625e5d', '#3c4048');
    shape(ctx, [[0, 728], [1920, 701], [1920, 1080], [0, 1080]], '#4a4e4c');
    line(ctx, [[0, 821], [1920, 792]], '#8e8274', 9);
    line(ctx, [[0, 836], [1920, 806]], '#292f36', 6);
    house(ctx, 229, 729, 1.59, '#665954', '#3e3b43', true);
    fill(ctx, '#3b393b', 436, 353, 205, 374);
    shape(ctx, [[465, 715], [603, 715], [748, 788], [416, 790]], '#c899693b');
    fill(ctx, '#bc9466', 445, 365, 184, 361);
    fill(ctx, '#6a5044', 464, 374, 154, 344);
    fill(ctx, '#a78262', 493, 382, 88, 308);
    fill(ctx, '#3a3539', 444, 716, 186, 11);
    fill(ctx, '#544744', 413, 728, 247, 17);
    fill(ctx, '#6d5c4f', 400, 745, 273, 14);
    fill(ctx, '#bc9973', 650, 422, 16, 27);
    fill(ctx, '#d8b383', 656, 426, 6, 12);
    for (const [x, y, w] of [[149, 719, 68], [99, 736, 71], [682, 722, 34]]) {
        fill(ctx, '#423d3c', x, y - 46, w, 46);
        line(ctx, [[x, y - 45], [x + 8, y - 59], [x + w, y - 48]], '#9c8468', 4);
    }
    grains(220, (u, v, n) => fill(ctx, '#b3a39128', u * WIDTH, 846 + 234 * v, 2 + n * 13, 2));
}

const sets = {room, lot, street, pit, seam, water: ctx => work(ctx, false),
    clay: ctx => work(ctx, true), move, stoop, block,
    roadside: ctx => crop(ctx, street, 688, 497, 2),
    window: ctx => crop(ctx, room, 58, 196, 1.6)};

export function setPainter() {
    const plates = new Map();
    return (ctx, name) => {
        if (!plates.has(name)) {
            const plate = document.createElement('canvas');
            plate.width = WIDTH;
            plate.height = HEIGHT;
            sets[name](plate.getContext('2d'));
            // A worksite or matched cut only needs two plates in one shot.
            if (plates.size === 2) plates.delete(plates.keys().next().value);
            plates.set(name, plate);
        }
        ctx.drawImage(plates.get(name), 0, 0);
    };
}
