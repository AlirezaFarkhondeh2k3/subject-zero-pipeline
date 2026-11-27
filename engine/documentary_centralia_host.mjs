import {ease, shape, line, label, vignette} from './documentary_centralia_proof.mjs';
import {paintCaption} from './landscape_captions.mjs';

function fill(ctx, color, x, y, w, h) {
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, h);
}

function sky(ctx, top, horizon) {
    const gradient = ctx.createLinearGradient(0, 0, 0, 760);
    gradient.addColorStop(0, top);
    gradient.addColorStop(1, horizon);
    fill(ctx, gradient, 0, 0, 1920, 1080);
}

function hills(ctx, ground) {
    shape(ctx, [[0, 628], [275, 484], [490, 530], [744, 414], [1050, 481],
        [1280, 402], [1630, 510], [1920, 430], [1920, 1080], [0, 1080]], ground);
}

function smoke(ctx, x, y, seconds, strength) {
    for (let i = 0; i < 7; i++) {
        const p = (seconds * .32 + i / 7) % 1;
        ctx.globalAlpha = strength * (1 - p) * Math.min(1, p * 8);
        ctx.fillStyle = '#c5cec0';
        ctx.beginPath();
        ctx.ellipse(x + p * 103 + 11 * Math.sin(p * 6), y - p * 190,
            13 + p * 47, 8 + p * 24, -.25, 0, Math.PI * 2);
        ctx.fill();
    }
    ctx.globalAlpha = 1;
}

function room(ctx, gone, heat) {
    sky(ctx, '#27373c', '#b3a78a');
    hills(ctx, '#5e6756');
    shape(ctx, [[0, 718], [1120, 688], [1920, 737], [1920, 1080], [0, 1080]], '#4b5748');
    shape(ctx, [[1158, 688], [1268, 688], [1495, 1080], [1087, 1080]], '#8c8068');
    if (!gone) {
        fill(ctx, '#464e48', 0, 0, 1030, 720);
        fill(ctx, '#464e48', 1030, 0, 655, 242);
        fill(ctx, '#333d3c', 1410, 242, 510, 478);
        fill(ctx, '#231f1e', 989, 214, 434, 48);
        fill(ctx, '#252523', 989, 214, 49, 531);
        fill(ctx, '#252523', 1380, 214, 43, 531);
        fill(ctx, '#b39a71', 100, 317, 285, 195);
        fill(ctx, '#8f9f91', 113, 330, 259, 169);
        fill(ctx, '#bea887', 236, 330, 11, 169);
        fill(ctx, '#bea887', 113, 405, 259, 11);
        fill(ctx, '#3a3830', 0, 685, 989, 25);
        fill(ctx, '#3a3830', 1423, 685, 497, 25);
        shape(ctx, [[0, 710], [1920, 710], [1920, 1080], [0, 1080]], '#75634e');
        for (const x of [130, 400, 705, 1000, 1340, 1660]) {
            line(ctx, [[x, 710], [960 + (x - 960) * 1.65, 1080]], '#524638', 5);
        }
        fill(ctx, '#a99574', 1038, 712, 342, 15);
        if (heat > 0) {
            const glow = ctx.createRadialGradient(1280, 872, 7, 1280, 872, 192);
            glow.addColorStop(0, `rgba(238,129,61,${.65 * heat})`);
            glow.addColorStop(1, '#191c2000');
            shape(ctx, [[0, 838], [1920, 838], [1920, 1080], [0, 1080]], '#1b2023');
            fill(ctx, glow, 1050, 838, 460, 186);
            line(ctx, [[0, 838], [1920, 838]], '#312b26', 12);
        }
    } else {
        shape(ctx, [[980, 718], [1425, 718], [1467, 751], [955, 751]], '#a49c84');
        fill(ctx, '#726e5e', 955, 751, 512, 18);
        fill(ctx, '#777768', 936, 769, 543, 28);
    }
}

function street(ctx) {
    sky(ctx, '#526565', '#c3b393');
    hills(ctx, '#626e5c');
    shape(ctx, [[0, 740], [1920, 676], [1920, 1080], [0, 1080]], '#54584e');
    line(ctx, [[0, 795], [1920, 731]], '#a0977e', 11);
    line(ctx, [[-50, 1072], [1910, 817]], '#817c68', 9);
    fill(ctx, '#7a7462', 139, 480, 392, 250);
    shape(ctx, [[97, 494], [345, 303], [587, 494]], '#464540');
    fill(ctx, '#bcac83', 191, 520, 93, 89);
    fill(ctx, '#454940', 333, 532, 93, 198);
    fill(ctx, '#4c4941', 1390, 429, 33, 321);
    line(ctx, [[1381, 470], [1480, 470]], '#4c4941', 13);
}

function pit(ctx, seconds, noticed) {
    sky(ctx, '#566660', '#c1aa89');
    hills(ctx, '#606a55');
    fill(ctx, '#716b53', 0, 563, 1920, 517);
    for (const [x, y] of [[1080, 485], [1150, 490], [1224, 472], [1286, 488], [1358, 473], [1420, 491]]) {
        shape(ctx, [[x, y + 42], [x + 2, y + 10], [x + 12, y], [x + 33, y + 1],
            [x + 39, y + 12], [x + 40, y + 42]], '#737768');
    }
    shape(ctx, [[615, 635], [954, 521], [1400, 561], [1710, 677],
        [1400, 827], [920, 802]], '#3e392f');
    shape(ctx, [[739, 661], [959, 559], [1377, 593], [1585, 676], [1345, 737], [952, 742]], '#534737');
    line(ctx, [[615, 635], [954, 521], [1400, 561], [1710, 677]], '#b09875', 12);
    smoke(ctx, 1220, 682, seconds, .65 * noticed);
    shape(ctx, [[0, 721], [471, 744], [716, 797], [1030, 1080], [0, 1080]], '#514f40');
}

function seam(ctx, p) {
    sky(ctx, '#272927', '#463a31');
    shape(ctx, [[0, 240], [321, 422], [588, 351], [959, 423], [1200, 331],
        [1520, 394], [1920, 211], [1920, 0], [0, 0]], '#41382f');
    shape(ctx, [[0, 550], [310, 490], [608, 499], [970, 565], [1200, 515], [1920, 565],
        [1920, 810], [1170, 728], [967, 769], [622, 696], [310, 738], [0, 705]], '#1c2424');
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, 260 + 1380 * p, 1080);
    ctx.clip();
    line(ctx, [[107, 638], [322, 632], [548, 571], [768, 633], [1000, 613],
        [1220, 670], [1570, 645]], '#9f503b', 16);
    line(ctx, [[107, 638], [322, 632], [548, 571], [768, 633], [1000, 613],
        [1220, 670], [1570, 645]], '#e7a368', 5);
    ctx.restore();
}

function work(ctx, age, clay, burning, seconds) {
    sky(ctx, clay ? '#3f4643' : '#777769', '#9c8b73');
    shape(ctx, [[0, 545], [358, 494], [780, 560], [1342, 499], [1920, 581],
        [1920, 1080], [0, 1080]], '#4e4238');
    if (clay) {
        shape(ctx, [[354, 680], [870, 537], [1420, 581], [1605, 746], [827, 815]], '#8f7156');
        line(ctx, [[354, 680], [827, 815], [1605, 746]], '#563f33', 13);
        smoke(ctx, 1549, 746, seconds, .56 * burning);
        return;
    }
    for (const x of [426, 628]) {
        shape(ctx, [[x - 92, 0], [x + 50, 0], [x + 46, 616], [x + 131, 674], [x + 108, 709],
            [x - 107, 710], [x - 109, 657]], '#343530');
    }
    line(ctx, [[0, 783], [229, 793], [462, 816], [725, 765], [965, 381]], '#293431', 27);
    if (age >= 0) {
        for (let i = 0; i < 13; i++) {
            const p = (age * .91 + i / 13) % 1;
            const x = 965 + 430 * p;
            const y = 381 - 146 * p + 430 * p * p;
            line(ctx, [[x, y], [x + 33, y + 24 * p]], '#bdcdbe', 6);
        }
        smoke(ctx, 1392, 683, seconds, .48);
    }
}

function move(ctx, progress, leave, crack) {
    sky(ctx, '#344251', '#8c7770');
    fill(ctx, '#454642', 0, 717, 1920, 363);
    ctx.save();
    ctx.globalAlpha = crack;
    line(ctx, [[130, 948], [318, 846], [458, 859], [556, 775]], '#292b2a', 11);
    ctx.restore();
    fill(ctx, '#55504b', 207, 259, 598, 472);
    shape(ctx, [[133, 285], [515, 107], [892, 285]], '#343437');
    fill(ctx, leave > 0 ? '#333535' : '#c99f6e', 445, 365, 184, 365);
    const walk = (progress - .22) / .30;
    const x = 531 + 285 * ease(walk);
    if (walk < 1 && leave === 0) {
        ctx.beginPath();
        ctx.arc(x, 490, 27, 0, Math.PI * 2);
        ctx.fillStyle = '#353837';
        ctx.fill();
        fill(ctx, '#353837', x - 22, 516, 49, 109);
        for (const d of [-1, 1]) {
            const stride = d * Math.sin(ease(walk) * 28) * 23;
            line(ctx, [[x + d * 13, 607], [x + d * 18 + stride, 688]], '#353837', 18);
        }
        fill(ctx, '#aa8e66', x + 9, 525, 65, 57);
    }
    const truck = 785 + 1040 * leave;
    fill(ctx, '#848371', truck, 513, 443, 208);
    fill(ctx, '#63695f', truck + 443, 605, 157, 116);
    fill(ctx, '#9eaaa0', truck + 459, 614, 74, 48);
    for (const offset of [80, 508]) {
        ctx.beginPath();
        ctx.arc(truck + offset, 727, 36, 0, Math.PI * 2);
        ctx.fillStyle = '#292e2e';
        ctx.fill();
    }
}

export function installTreatment(canvas, data, drawActors) {
    const ctx = canvas.getContext('2d');
    window.render = time => {
        const frame = Math.min(data.duration_frames - 1, Math.max(0, Math.round(time * data.fps)));
        const shot = data.shots.find(s => frame >= s.start_frame && frame < s.end_frame);
        const marks = data.hostMarks[shot.id];
        const seconds = (frame - shot.start_frame) / data.fps;
        const progress = (frame - shot.start_frame) / (shot.end_frame - shot.start_frame - 1);
        const rise = (word, frames = 18) => ease((frame - marks[word]) / frames);
        ctx.save();
        switch (shot.id) {
            case 'room': room(ctx, false, rise('fire', 12)); break;
            case 'street': street(ctx); break;
            case 'pit': pit(ctx, seconds, rise('spotted')); break;
            case 'seam': seam(ctx, rise('reached', 47)); break;
            case 'work': work(ctx, (frame - marks.water) / data.fps,
                frame >= marks.clay, rise('burning', 12), seconds); break;
            case 'move': move(ctx, progress, rise('leave', 42), rise('give', 8)); break;
            case 'lot': room(ctx, frame >= marks.down, 0); break;
        }
        drawActors(frame);
        vignette(ctx, canvas);
        label(ctx, 'ILLUSTRATIVE RECONSTRUCTION', 102, 77, 29, '#dfd9c7');
        if (shot.id === 'street' && frame >= marks.Centralia) {
            label(ctx, 'Centralia, Pennsylvania', 102, 138, 50);
        }
        if (shot.id === 'pit') label(ctx, 'May 1962', 102, 138, 56);
        const cue = data.hostCues.find(c => frame >= c.start_frame && frame < c.end_frame);
        if (cue) paintCaption(ctx, cue, frame, canvas.width);
        ctx.restore();
    };
}
