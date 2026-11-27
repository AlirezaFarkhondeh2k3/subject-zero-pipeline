// Original visual treatments for the shared fictional Second Signal fixture.
function label(ctx, text, x, y, size, color = '#e8e4d5') {
    ctx.font = `bold ${size}px monospace`;
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
}

function investigation(ctx, width, height, frame, reveal, reaction, hit) {
    ctx.fillStyle = '#121923';
    ctx.fillRect(0, 0, width, height);
    ctx.strokeStyle = '#263542';
    ctx.lineWidth = 2;
    ctx.beginPath();
    for (let y = 180; y < 900; y += 72) {
        ctx.moveTo(110, y);
        ctx.lineTo(1810, y);
    }
    ctx.stroke();
    label(ctx, 'CREW COUNT DISCREPANCY', 112, 160, 66);
    const cards = [
        {x: 112, title: 'KNOWN CREW', count: '01', color: '#a3c2ca'},
        {x: 1000, title: 'SHIP REPORT', count: frame < reveal ? '…' : '02', color: '#f4b668'},
    ];
    for (const {x, title, count, color} of cards) {
        ctx.fillStyle = '#202c39';
        ctx.fillRect(x, 288, 808, 478);
        label(ctx, title, x + 54, 384, 42, color);
        label(ctx, count, x + 54, 640, 200, color);
    }
    if (reaction) {
        const progress = Math.min(1, (frame - reaction.start_frame) / Math.max(1, hit - reaction.start_frame));
        ctx.fillStyle = '#f4b668';
        ctx.fillRect(112, 828, 1696 * progress, 8);
        label(ctx, frame < hit ? 'CHECKING FOR CORRECTION' : 'COUNT UNCHANGED', 112, 906, 42, '#f4b668');
    }
}

function surveillance(ctx, width, height, frame, reveal, reaction, hit) {
    const center = reaction ? 980 : 850;
    const near = reaction ? 1.20 : 1;
    ctx.fillStyle = '#282623';
    ctx.fillRect(0, 0, width, height);
    for (const [points, color] of [
        [[[0, 0], [width, 0], [center + 240, 395], [center - 240, 395]], '#4a493b'],
        [[[0, 0], [center - 240, 395], [center - 240, 695], [0, height]], '#797456'],
        [[[width, 0], [center + 240, 395], [center + 240, 695], [width, height]], '#646044'],
        [[[0, height], [center - 240, 695], [center + 240, 695], [width, height]], '#3d392f'],
    ]) {
        ctx.fillStyle = color;
        ctx.beginPath();
        for (const [i, [x, y]] of points.entries()) {
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.closePath();
        ctx.fill();
    }
    ctx.fillStyle = '#272d27';
    ctx.fillRect(center - 86, 456, 172, 239);
    ctx.shadowBlur = 34;
    ctx.shadowColor = '#bfdf91';
    label(ctx, frame < reveal ? 'SCANNING' : 'CREW: 2', center + 112, 524, 64 * near, '#bfdf91');
    ctx.shadowBlur = 0;
    ctx.fillStyle = 'rgba(5,9,6,0.19)';
    for (let y = 1; y < height; y += 6) ctx.fillRect(0, y, width, 2);
    label(ctx, 'CAM 02 / SERVICE CORRIDOR', 112, 160, 46, '#e0dfae');
    if (reaction && frame >= hit) label(ctx, 'COUNT UNCHANGED', 112, 906, 42, '#e0dfae');
}

export function installTreatment(canvas, data) {
    const style = new URLSearchParams(window.location.search).get('treatment') ?? 'scifi-toon';
    if (!['scifi-toon', 'visual-investigation', 'backrooms-crt'].includes(style)) {
        throw new Error(`Unknown comparison treatment: ${style}`);
    }
    const drawScene = window.render;
    const ctx = canvas.getContext('2d');
    const {width, height} = canvas;
    const second = data.shots[1];
    const reveal = Math.ceil(data.shots[0].action * data.fps - 1e-8);
    const hit = Math.ceil(second.hit * data.fps - 1e-8);
    window.render = (time) => {
        const frame = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const reaction = frame >= second.start_frame ? second : null;
        ctx.save();
        if (style === 'scifi-toon') drawScene(frame / data.fps);
        else if (style === 'visual-investigation') investigation(ctx, width, height, frame, reveal, reaction, hit);
        else surveillance(ctx, width, height, frame, reveal, reaction, hit);
        ctx.fillStyle = '#111820';
        ctx.fillRect(98, 970, 635, 52);
        label(ctx, `FICTIONAL STUDY / FRAME ${String(frame).padStart(3, '0')}`, 112, 1009, 32);
        ctx.restore();
    };
}
