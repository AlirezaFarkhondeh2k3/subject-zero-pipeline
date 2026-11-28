export function stepProgress(frame, from, to) {
    return Math.max(0, Math.min(1, (frame - from) / (to - from)));
}
