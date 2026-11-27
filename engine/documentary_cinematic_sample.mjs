// Alternating ground/cabin full-bleed compositions over the existing scene renderer.
export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d');
    const base = window.render;
    const width = canvas.width;
    const height = canvas.height;
    const top = ctx.createLinearGradient(0, 0, 0, 255);
    top.addColorStop(0, 'rgba(9, 15, 22, .87)');
    top.addColorStop(1, 'rgba(9, 15, 22, 0)');
    const edges = ctx.createRadialGradient(960, 500, 395, 960, 500, 1070);
    edges.addColorStop(0, 'rgba(8, 13, 19, 0)');
    edges.addColorStop(1, 'rgba(8, 13, 19, .46)');
    window.render = time => {
        const frame = Math.min(data.duration_frames - 1, Math.max(0, Math.round(time * data.fps)));
        const shot = data.shots.find(item => frame >= item.start_frame && frame < item.end_frame);
        base(frame / data.fps);
        ctx.save();
        ctx.fillStyle = edges;
        ctx.fillRect(0, 0, width, height);
        ctx.fillStyle = top;
        ctx.fillRect(0, 0, width, 255);
        ctx.fillStyle = '#e8eee9';
        ctx.font = 'bold 26px Arial';
        ctx.fillText('STYLIZED REENACTMENT', 110, 80);
        ctx.font = 'bold 44px Arial';
        ctx.fillText(shot.id === 'bean' ? 'ALAN BEAN  /  COMMAND MODULE' : 'JOHN AARON  /  MISSION CONTROL',
                     110, 143);
        ctx.restore();
    };
}
