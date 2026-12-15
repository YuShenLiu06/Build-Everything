//! Orthographic CPU renderer. Stdin carries a textured triangle mesh and camera array.
use std::io::{self, Read, Write};
type V = [f32; 3];
fn dot(a: V, b: V) -> f32 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
fn cross(a: V, b: V) -> V {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}
fn dir(yaw: f32, pitch: f32) -> V {
    let (s, c) = yaw.to_radians().sin_cos();
    let (p, q) = pitch.to_radians().sin_cos();
    [q * s, p, q * c]
}
#[derive(Clone, Copy)]
struct Vertex {
    pos: V,
    n: V,
    uv: [f32; 2],
    color: V,
}
struct Mesh {
    v: Vec<Vertex>,
    faces: Vec<[usize; 3]>,
    tex: Vec<u8>,
    tw: usize,
    th: usize,
}
struct View {
    size: usize,
    points: Vec<V>,
}
impl Mesh {
    fn project(&self, size: usize, yaw: f32, pitch: f32, zoom: f32) -> View {
        let z = dir(yaw, pitch);
        let x = dir(yaw + 90., 0.);
        let y = cross(x, z);
        let mut lo = [f32::INFINITY; 2];
        let mut hi = [f32::NEG_INFINITY; 2];
        let mut points: Vec<_> = self
            .v
            .iter()
            .map(|v| {
                let p = [dot(v.pos, x), dot(v.pos, y), dot(v.pos, z)];
                for i in 0..2 {
                    lo[i] = lo[i].min(p[i]);
                    hi[i] = hi[i].max(p[i]);
                }
                p
            })
            .collect();
        let scale = size as f32 * 0.89 * zoom / (hi[0] - lo[0]).max(hi[1] - lo[1]).max(0.01);
        for p in &mut points {
            for i in 0..2 {
                p[i] = (p[i] - (lo[i] + hi[i]) * 0.5) * scale + size as f32 * 0.5;
            }
        }
        View { size, points }
    }

    fn raster(&self, view: &View, mut draw: impl FnMut(usize, [usize; 3], V, &[u8])) -> Vec<f32> {
        let n = view.size;
        let mut depth = vec![f32::NEG_INFINITY; n * n];
        for &face in &self.faces {
            let [a, b, c] = face.map(|i| view.points[i]);
            let x1 = b[0] - a[0];
            let y1 = b[1] - a[1];
            let x2 = c[0] - a[0];
            let y2 = c[1] - a[1];
            let det = x1 * y2 - x2 * y1;
            if det.abs() < 0.00001 {
                continue;
            }
            let [u, v, w] = face.map(|i| self.v[i].uv);
            let lo = |i: usize| a[i].min(b[i]).min(c[i]).max(0.) as usize;
            let hi = |i: usize| (a[i].max(b[i]).max(c[i]).ceil() as usize).min(n);
            for j in lo(1)..hi(1) {
                let dy = j as f32 + 0.5 - a[1];
                for i in lo(0)..hi(0) {
                    let dx = i as f32 + 0.5 - a[0];
                    let q = (dx * y2 - dy * x2) / det;
                    let r = (dy * x1 - dx * y1) / det;
                    let p = 1. - q - r;
                    if p.min(q).min(r) < -0.0001 {
                        continue;
                    }
                    let k = j * n + i;
                    let z = a[2] * p + b[2] * q + c[2] * r;
                    if z <= depth[k] {
                        continue;
                    }
                    let uv = |axis: usize, len: usize| {
                        (((u[axis] * p + v[axis] * q + w[axis] * r) * len as f32) as usize)
                            .min(len - 1)
                    };
                    let idx = 4 * (uv(1, self.th) * self.tw + uv(0, self.tw));
                    let rgba = &self.tex[idx..idx + 4];
                    if rgba[3] < 24 {
                        continue;
                    }
                    depth[k] = z;
                    draw(k, face, [p, q, r], rgba);
                }
            }
        }
        depth
    }

    fn render(&self, sun: &View, shadow: &[f32], size: usize, cam: V) -> Vec<u8> {
        let view = self.project(size * 2, cam[0], cam[1], cam[2]);
        let n = view.size;
        let mut image = vec![[0u8; 3]; n * n];
        for (y, row) in image.chunks_mut(n).enumerate() {
            let t = y as f32 / n as f32;
            row.fill([
                (123. + 102. * t) as u8,
                (181. + 58. * t) as u8,
                (231. + 20. * t) as u8,
            ]);
        }
        let light = dir(-32., 48.);
        let sw = sun.size;
        self.raster(&view, |k, face, bary, tex| {
            let normal = self.v[face[0]].n;
            let lambert = dot(normal, light).max(0.);
            let mut occ = 0.;
            if lambert > 0. {
                let [x, y, z]: V =
                    std::array::from_fn(|axis| dot(face.map(|i| sun.points[i][axis]), bary));
                let bias = 0.045 + 0.055 * (1. - lambert);
                for oy in -1..=1 {
                    for ox in -1..=1 {
                        let i = (x as i32 + ox).clamp(0, sw as i32 - 1) as usize;
                        let j = (y as i32 + oy).clamp(0, sw as i32 - 1) as usize;
                        if shadow[j * sw + i] > z + bias {
                            occ += 1. / 9.;
                        }
                    }
                }
            }
            let sky = 0.64 + 0.15 * normal[1] + 0.035 * normal[2];
            let sunlit = lambert * (1. - occ) * 0.56;
            let ambient = [0.96, 1.01, 1.11];
            let warm = [1.12, 1.015, 0.86];
            for c in 0..3 {
                let tint = dot(face.map(|i| self.v[i].color[c]), bary)
                    .max(0.)
                    .powf(0.68);
                let radiance = tint * (ambient[c] * sky + warm[c] * sunlit);
                image[k][c] = (tex[c] as f32 * radiance) as u8;
            }
        });
        let mut out = Vec::with_capacity(size * size * 3);
        for j in (0..n).step_by(2) {
            for i in (0..n).step_by(2) {
                let k = j * n + i;
                for c in 0..3 {
                    let sum = image[k][c] as u16
                        + image[k + 1][c] as u16
                        + image[k + n][c] as u16
                        + image[k + n + 1][c] as u16;
                    out.push(((sum + 2) / 4) as u8);
                }
            }
        }
        out
    }
}

fn main() -> io::Result<()> {
    let mut raw = Vec::new();
    io::stdin().lock().read_to_end(&mut raw)?;
    let mut words = raw
        .chunks_exact(4)
        .map(|b| u32::from_le_bytes(b.try_into().unwrap()));
    let [nv, nt, tw, th, size, nc] = std::array::from_fn(|_| words.next().unwrap() as usize);
    let mut float = || f32::from_bits(words.next().unwrap());
    let cams: Vec<V> = (0..nc).map(|_| std::array::from_fn(|_| float())).collect();
    let v = (0..nv)
        .map(|_| Vertex {
            pos: std::array::from_fn(|_| float()),
            n: std::array::from_fn(|_| float()),
            uv: std::array::from_fn(|_| float()),
            color: std::array::from_fn(|_| float()),
        })
        .collect();
    let faces = (0..nt)
        .map(|_| std::array::from_fn(|_| words.next().unwrap() as usize))
        .collect();
    let tex = raw[raw.len() - tw * th * 4..].to_vec();
    let mesh = Mesh {
        v,
        faces,
        tex,
        tw,
        th,
    };
    let sun = mesh.project(3072, -32., 48., 1.06);
    let shadow = mesh.raster(&sun, |_, _, _, _| {});
    let mut out = io::stdout().lock();
    for group in cams.chunks(4) {
        std::thread::scope(|scope| -> io::Result<()> {
            let handles: Vec<_> = group
                .iter()
                .map(|&cam| {
                    let (m, s, d) = (&mesh, &sun, &shadow);
                    scope.spawn(move || m.render(s, d, size, cam))
                })
                .collect();
            for handle in handles {
                out.write_all(&handle.join().unwrap())?;
            }
            Ok(())
        })?;
    }
    Ok(())
}
