export function paintCaption(ctx, cue, frame, width, {maxWidth = 1400, baseline = 1019} = {}) {
    ctx.font = 'bold 52px Arial';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    const space = ctx.measureText(' ').width;
    const lines = [[]];
    let lineWidth = 0;
    for (const word of cue.words) {
        const wordWidth = ctx.measureText(word.text).width;
        let line = lines.at(-1);
        if (line.length && lineWidth + space + wordWidth > maxWidth) {
            line = [];
            lines.push(line);
            lineWidth = 0;
        }
        lineWidth += (line.length ? space : 0) + wordWidth;
        line.push({word, wordWidth});
    }
    if (lines.length > 2) throw new Error('Caption exceeds the two-line region');
    for (const [index, line] of lines.entries()) {
        const length = line.reduce((total, item) => total + item.wordWidth, 0) + space * (line.length - 1);
        let x = (width - length) / 2;
        const y = baseline - (lines.length - 1 - index) * 55;
        ctx.fillStyle = '#081019e8';
        ctx.fillRect(x - 19, y - 44, length + 38, 55);
        for (const {word, wordWidth} of line) {
            const age = frame - word.emphasis_frame;
            const emphasized = word.emphasis_frame !== undefined && age >= 0;
            const lift = emphasized && age < 8 ? 5 * Math.sin(Math.PI * age / 8) : 0;
            ctx.fillStyle = emphasized ? '#ffd28c' : '#f5f6f3';
            ctx.fillText(word.text, x, y - lift);
            x += wordWidth + space;
        }
    }
}
