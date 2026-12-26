"""python pipeline/lay.py <photo> <dir/shot> <out.png> [strength] [dx,dy,scale,degrees]
Puts the real dial, hands and lettered ring back into a photograph an image model made from a guide (worn.py). The model keeps
the watch almost where it was, but turns it a hair and cannot write: the head is found again by matching, fitted in perspective,
given the photograph's own light, and blended at the rim. A hint (shift in head widths, scale, turn) starts the search when the model has moved it a long way. Case and leather stay the photograph's."""
import sys
import cv2
import numpy as np

photo, base, out = sys.argv[1:4]
k = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
rd = lambda n: cv2.imread(f'{base}-{n}.png', cv2.IMREAD_UNCHANGED).astype(np.float32) / 255
w, head, dial = rd('watch'), rd('head')[..., 3], rd('dial')[..., 3]
W = w.shape[1]
p = cv2.imread(photo)
H = round(W * p.shape[0] / p.shape[1])
p = cv2.resize(p, (W, H), interpolation=cv2.INTER_AREA)
ys, xs = np.where(head > .5)
size = max(np.ptp(xs), np.ptp(ys)); m = round(size * .22)
x0, x1, y0, y1 = max(0, xs.min() - m), min(W, xs.max() + m), max(0, ys.min() - m), min(H, ys.max() + m)
up = 900 / size                                    # work on the head at a fixed size, whatever its share of the picture
crop = lambda i: cv2.resize(i[y0:y1, x0:x1], None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
hm = crop(head)
rgb = np.clip(crop(w[..., :3]), 0, 1); P = crop(p.astype(np.float32) / 255)
flat = rgb * hm[..., None] + np.float32(cv2.mean(P)[:3]) * (1 - hm[..., None])
g8 = lambda i: cv2.createCLAHE(3, (6, 6)).apply(np.uint8(np.clip(cv2.cvtColor(i.astype(np.float32), cv2.COLOR_BGR2GRAY), 0, 1) * 255))
A, B = g8(flat), g8(P)
sift = cv2.SIFT_create(6000, contrastThreshold=.015)
ka, da = sift.detectAndCompute(A, np.uint8(hm > .5) * 255); kb, db = sift.detectAndCompute(B, None)
good = []
for a, b in cv2.BFMatcher().knnMatch(da, db, k=2):
    u, v = np.float32(ka[a.queryIdx].pt), np.float32(kb[a.trainIdx].pt)
    turn = abs((ka[a.queryIdx].angle - kb[a.trainIdx].angle + 180) % 360 - 180)
    if a.distance < .86 * b.distance and np.hypot(*(u - v)) < 170 and turn < 25: good.append((u, v))
N, n = np.eye(3), 0
if len(good) >= 8:
    a, b = np.float32([g[0] for g in good]), np.float32([g[1] for g in good])
    Af, inl = cv2.estimateAffine2D(a, b, ransacReprojThreshold=14, maxIters=8000)
    if Af is not None and .75 < np.sqrt(abs(np.linalg.det(Af[:, :2]))) < 1.25 and inl.sum() >= 7: N, n = np.vstack([Af, [0, 0, 1]]), int(inl.sum())


def edges(i, s):
    g = cv2.GaussianBlur(i.astype(np.float32), (0, 0), 1.5)
    e = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    return cv2.GaussianBlur(np.minimum(e, np.percentile(e, 97)), (0, 0), s)


def score(N, s=5):
    q = cv2.warpPerspective(edges(A, s) * inner, N, B.shape[::-1]); mm = cv2.warpPerspective(inner, N, B.shape[::-1]) > .5
    return float(np.corrcoef(q[mm], edges(B, s)[mm])[0, 1])


if len(sys.argv) > 5:
    dx, dy, sc0, deg = map(float, sys.argv[5].split(','))
    dm = cv2.moments(np.float32(crop(dial) > .5)); cx, cy = dm['m10'] / dm['m00'], dm['m01'] / dm['m00']
    N = np.vstack([cv2.getRotationMatrix2D((cx, cy), deg, sc0), [0, 0, 1]]); N[:2, 2] += (dx * 900, dy * 900)
lo = .75 if len(sys.argv) <= 5 else .6
inner = cv2.dilate(np.float32(hm > .5), np.ones((13, 13)))
best = (score(N), N, 'match')
for start in (N, np.eye(3)):
    M = np.float32(start)
    for s, mode in ((14, cv2.MOTION_AFFINE), (7, cv2.MOTION_AFFINE), (5, cv2.MOTION_HOMOGRAPHY), (3, cv2.MOTION_HOMOGRAPHY)):
        try:
            X = M[:2].copy() if mode == cv2.MOTION_AFFINE else M.copy()
            valid = np.uint8(cv2.warpPerspective(inner, M, B.shape[::-1]) > .5) * 255
            _, X = cv2.findTransformECC(edges(A, s), edges(B, s), X, mode, (3, 250, 1e-6), valid, 5)
            M = np.float32(np.vstack([X, [0, 0, 1]])) if mode == cv2.MOTION_AFFINE else X
            sc = np.sqrt(abs(np.linalg.det(M[:2, :2])))
            if lo < sc < 1.25 and score(M) > best[0]: best = (score(M), M.astype(float), f'refined {s}')
        except cv2.error: break
cor, N, how = best
O = np.array([[up, 0, -x0 * up], [0, up, -y0 * up], [0, 0, 1.]])
F = np.linalg.inv(O) @ N @ O
c = np.array([(x0 + x1) / 2, (y0 + y1) / 2, 1]); d = F @ c; d = d / d[2] - c
print(f'{n} matches, {how}, correlation {cor:.3f}, moved {d[0]:.1f} {d[1]:.1f}px, scale {np.sqrt(abs(np.linalg.det(N[:2, :2]))):.3f}')

warp = lambda i: cv2.warpPerspective(i, F, (W, H), flags=cv2.INTER_CUBIC)
al = np.clip(warp(dial), 0, 1)
r = np.clip(warp(w[..., :3]), 0, 1)
lin = lambda v: np.power(np.clip(v, 0, 1), 2.2)
R, Q = lin(r), lin(p.astype(np.float32) / 255)
core = np.float32(al > .98)
sg = np.sqrt(core.sum()) / 6
bl = lambda i: cv2.GaussianBlur(i * core[..., None], (0, 0), sg)
nn = np.maximum(cv2.GaussianBlur(core, (0, 0), sg), 1e-3)[..., None]
gain = np.clip((bl(Q) / nn + .004) / (bl(R) / nn + .004), .25, 4) ** k
L = R * gain
L = np.where(L > .8, .8 + .2 * np.tanh((L - .8) / .2), L)
res = np.power(np.clip(L, 0, 1), 1 / 2.2)
res += cv2.GaussianBlur(np.random.default_rng(3).normal(0, .011, res.shape[:2]).astype(np.float32), (0, 0), .7)[..., None]
f = max(1.0, size / 260)
e = cv2.GaussianBlur(cv2.erode(al, np.ones((3, 3)), iterations=max(1, round(f * .8))), (0, 0), f * .7)[..., None]
o = p.astype(np.float32) / 255 * (1 - e) + np.clip(res, 0, 1) * e
cv2.imwrite(out, np.clip(o * 255 + .5, 0, 255).astype(np.uint8))
