/* DSAnimStudio-style WebGL2 3D Character, Weapon & Wireframe Hitbox Viewer for ERR Sweeps */
(() => {
  "use strict";

  const MAX_BONES = 72;
  const ENEMY_HURT_R = 0.30; // Elden Ring Tarnished (c0000) body hurtbox radius (m)

  function b64ToBytes(b64) {
    if (!b64) return new Uint8Array(0);
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  // Column-major 4x4 matrix utilities
  function m4Identity() {
    return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  }

  function m4Mul(a, b, out) {
    const o = out || new Float32Array(16);
    const a00 = a[0], a01 = a[4], a02 = a[8], a03 = a[12];
    const a10 = a[1], a11 = a[5], a12 = a[9], a13 = a[13];
    const a20 = a[2], a21 = a[6], a22 = a[10], a23 = a[14];
    const a30 = a[3], a31 = a[7], a32 = a[11], a33 = a[15];
    for (let c = 0; c < 4; c++) {
      const b0 = b[c * 4], b1 = b[c * 4 + 1], b2 = b[c * 4 + 2], b3 = b[c * 4 + 3];
      o[c * 4] = a00 * b0 + a01 * b1 + a02 * b2 + a03 * b3;
      o[c * 4 + 1] = a10 * b0 + a11 * b1 + a12 * b2 + a13 * b3;
      o[c * 4 + 2] = a20 * b0 + a21 * b1 + a22 * b2 + a23 * b3;
      o[c * 4 + 3] = a30 * b0 + a31 * b1 + a32 * b2 + a33 * b3;
    }
    return o;
  }

  function m4FromQuatTrans(qx, qy, qz, qw, tx, ty, tz, out) {
    const m = out || new Float32Array(16);
    const x2 = qx + qx, y2 = qy + qy, z2 = qz + qz;
    const xx = qx * x2, xy = qx * y2, xz = qx * z2;
    const yy = qy * y2, yz = qy * z2, zz = qz * z2;
    const wx = qw * x2, wy = qw * y2, wz = qw * z2;
    m[0] = 1 - (yy + zz);
    m[1] = xy + wz;
    m[2] = xz - wy;
    m[3] = 0;
    m[4] = xy - wz;
    m[5] = 1 - (xx + zz);
    m[6] = yz + wx;
    m[7] = 0;
    m[8] = xz + wy;
    m[9] = yz - wx;
    m[10] = 1 - (xx + yy);
    m[11] = 0;
    m[12] = tx;
    m[13] = ty;
    m[14] = tz;
    m[15] = 1;
    return m;
  }

  function m4InvertRigid(m, out) {
    const o = out || new Float32Array(16);
    const r00 = m[0], r10 = m[1], r20 = m[2];
    const r01 = m[4], r11 = m[5], r21 = m[6];
    const r02 = m[8], r12 = m[9], r22 = m[10];
    const tx = m[12], ty = m[13], tz = m[14];
    o[0] = r00; o[1] = r01; o[2] = r02; o[3] = 0;
    o[4] = r10; o[5] = r11; o[6] = r12; o[7] = 0;
    o[8] = r20; o[9] = r21; o[10] = r22; o[11] = 0;
    o[12] = -(r00 * tx + r10 * ty + r20 * tz);
    o[13] = -(r01 * tx + r11 * ty + r21 * tz);
    o[14] = -(r02 * tx + r12 * ty + r22 * tz);
    o[15] = 1;
    return o;
  }

  function m4Perspective(fovyRad, aspect, near, far) {
    const f = 1.0 / Math.tan(fovyRad * 0.5);
    const nf = 1.0 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, 2 * far * near * nf, 0,
    ]);
  }

  function m4LookAt(eye, target, up) {
    let zx = eye[0] - target[0], zy = eye[1] - target[1], zz = eye[2] - target[2];
    let len = Math.hypot(zx, zy, zz) || 1;
    zx /= len; zy /= len; zz /= len;
    let xx = up[1] * zz - up[2] * zy;
    let xy = up[2] * zx - up[0] * zz;
    let xz = up[0] * zy - up[1] * zx;
    len = Math.hypot(xx, xy, xz) || 1;
    xx /= len; xy /= len; xz /= len;
    const yx = zy * xz - zz * xy;
    const yy = zz * xx - zx * xz;
    const yz = zx * xy - zy * xx;
    return new Float32Array([
      xx, yx, zx, 0,
      xy, yy, zy, 0,
      xz, yz, zz, 0,
      -(xx * eye[0] + xy * eye[1] + xz * eye[2]),
      -(yx * eye[0] + yy * eye[1] + yz * eye[2]),
      -(zx * eye[0] + zy * eye[1] + zz * eye[2]),
      1,
    ]);
  }

  function m4Translate(tx, ty, tz) {
    return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, tx, ty, tz, 1]);
  }

  function m4RotateY(rad) {
    const c = Math.cos(rad), s = Math.sin(rad);
    return new Float32Array([c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1]);
  }

  function transformPt(m, p) {
    const x = p[0], y = p[1], z = p[2];
    return [
      m[0] * x + m[4] * y + m[8] * z + m[12],
      m[1] * x + m[5] * y + m[9] * z + m[13],
      m[2] * x + m[6] * y + m[10] * z + m[14],
    ];
  }

  function _segCylinderClosest(a, b, cx, cz, yMin, yMax) {
    const ax = a[0], ay = a[1], az = a[2];
    const dx = b[0] - ax, dy = b[1] - ay, dz = b[2] - az;
    const cands = [0.0, 1.0];
    if (Math.abs(dy) > 1e-7) {
      for (const yt of [yMin, yMax]) {
        const ty = (yt - ay) / dy;
        if (ty > 0.0 && ty < 1.0) cands.push(ty);
      }
    }
    const xzDen = dx * dx + dz * dz;
    if (xzDen > 1e-8) {
      const txz = -((ax - cx) * dx + (az - cz) * dz) / xzDen;
      if (txz > 0.0 && txz < 1.0) cands.push(txz);
    }
    const xyzDen = xzDen + dy * dy;
    if (xyzDen > 1e-8) {
      for (const yc of [yMin, yMax]) {
        const t3 = -((ax - cx) * dx + (ay - yc) * dy + (az - cz) * dz) / xyzDen;
        if (t3 > 0.0 && t3 < 1.0) cands.push(t3);
      }
    }
    let bestD2 = 1e18;
    let bestPt = [ax, ay, az];
    for (let i = 0; i < cands.length; i++) {
      const t = cands[i];
      const sx = ax + dx * t;
      const sy = ay + dy * t;
      const sz = az + dz * t;
      const cy = sy < yMin ? yMin : (sy > yMax ? yMax : sy);
      const ex = sx - cx, ey = sy - cy, ez = sz - cz;
      const d2 = ex * ex + ey * ey + ez * ez;
      if (d2 < bestD2) {
        bestD2 = d2;
        bestPt = [sx, sy, sz];
      }
    }
    return { dist: Math.sqrt(bestD2), pt: bestPt };
  }

  function distSegCylinderY(a, b, cx, cz, yMin, yMax) {
    return _segCylinderClosest(a, b, cx, cz, yMin, yMax).dist;
  }

  function closestSegCylinderPtY(a, b, cx, cz, yMin, yMax) {
    return _segCylinderClosest(a, b, cx, cz, yMin, yMax);
  }

  function distSegSphere(a, b, c) {
    const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2];
    const d2 = dx * dx + dy * dy + dz * dz;
    const t = d2 > 1e-8 ? Math.max(0, Math.min(1, ((c[0] - a[0]) * dx + (c[1] - a[1]) * dy + (c[2] - a[2]) * dz) / d2)) : 0;
    const px = a[0] + dx * t, py = a[1] + dy * t, pz = a[2] + dz * t;
    return { dist: Math.hypot(px - c[0], py - c[1], pz - c[2]), pt: [px, py, pz] };
  }

  function m4Scale(sx, sy, sz) {
    return new Float32Array([sx, 0, 0, 0, 0, sy, 0, 0, 0, 0, sz, 0, 0, 0, 0, 1]);
  }

  function m4Translate(x, y, z) {
    return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]);
  }

  function m4BasisForward(pos, dir, sc) {
    let fLen = Math.hypot(dir[0], dir[1], dir[2]);
    let fx = fLen > 1e-5 ? dir[0] / fLen : 0;
    let fy = fLen > 1e-5 ? dir[1] / fLen : 0;
    let fz = fLen > 1e-5 ? dir[2] / fLen : -1;
    let ux = 0, uy = 1, uz = 0;
    if (Math.abs(fy) > 0.94) { ux = 0; uy = 0; uz = 1; }
    let rx = uy * fz - uz * fy, ry = uz * fx - ux * fz, rz = ux * fy - uy * fx;
    const rLen = Math.hypot(rx, ry, rz) || 1;
    rx /= rLen; ry /= rLen; rz /= rLen;
    ux = fy * rz - fz * ry; uy = fz * rx - fx * rz; uz = fx * ry - fy * rx;
    return new Float32Array([
      rx * sc, ry * sc, rz * sc, 0,
      ux * sc, uy * sc, uz * sc, 0,
      -fx * sc, -fy * sc, -fz * sc, 0,
      pos[0], pos[1], pos[2], 1,
    ]);
  }

  // Convert ER left-handed space (+X=Left, -X=Right, +Y=Up, -Z=Forward) to WebGL right-handed space
  const M_ER_TO_GL = new Float32Array([-1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  // FLVER weapon (-Y blade) -> R_Weapon (+Y blade): 180 deg around Z
  const M_ATTACH_R = new Float32Array([-1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  // L_Weapon (-Y blade): 180 deg around Y keeps -Y forward and aligns -X cutting edge -> +X leading side
  const M_ATTACH_L = new Float32Array([-1, 0, 0, 0, 0, 1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1]);

  const MESH_VS = `#version 300 es
  precision highp float;
  layout(location=0) in vec3 aPos;
  layout(location=1) in vec3 aNrm;
  layout(location=2) in vec4 aBoneIdx;
  layout(location=3) in vec4 aBoneWgt;
  layout(location=4) in vec2 aUv;
  uniform mat4 uViewProj;
  uniform mat4 uModel;
  uniform mat4 uBones[${MAX_BONES}];
  uniform int uSkinned;
  out vec3 vNrm;
  out vec3 vWorldPos;
  out vec2 vUv;
  void main() {
    vec4 pos = vec4(aPos, 1.0);
    vec3 nrm = aNrm;
    if (uSkinned != 0) {
      int i0 = int(aBoneIdx.x);
      int i1 = int(aBoneIdx.y);
      int i2 = int(aBoneIdx.z);
      int i3 = int(aBoneIdx.w);
      mat4 skin = uBones[i0] * aBoneWgt.x + uBones[i1] * aBoneWgt.y + uBones[i2] * aBoneWgt.z + uBones[i3] * aBoneWgt.w;
      pos = skin * pos;
      nrm = mat3(skin) * nrm;
    }
    vec4 wp = uModel * pos;
    vWorldPos = wp.xyz;
    vNrm = normalize(mat3(uModel) * nrm);
    vUv = aUv;
    gl_Position = uViewProj * wp;
  }`;

  const MESH_FS = `#version 300 es
  precision highp float;
  in vec3 vNrm;
  in vec3 vWorldPos;
  in vec2 vUv;
  uniform sampler2D uTex;
  uniform sampler2D uNormTex;
  uniform sampler2D uMetalTex;
  uniform sampler2D uDetailAlbTex;
  uniform sampler2D uDetailNormTex;
  uniform int uHasTex;
  uniform int uHasNorm;
  uniform int uHasMetal;
  uniform int uHasDetailAlb;
  uniform int uHasDetailNorm;
  uniform vec2 uDetailScale;
  uniform float uDetailMult;
  uniform vec3 uCamPos;
  uniform vec3 uBaseColor;
  uniform vec3 uTint;
  uniform float uMetal;
  uniform float uRimBoost;
  uniform vec3 uRimColor;
  uniform float uOpacity;
  uniform int uUnlit;
  out vec4 outColor;

  vec3 perturbNormal(vec3 N, vec3 p, vec2 uv, vec3 mapN) {
    vec3 dp1 = dFdx(p);
    vec3 dp2 = dFdy(p);
    vec2 duv1 = dFdx(uv);
    vec2 duv2 = dFdy(uv);
    vec3 dp2perp = cross(dp2, N);
    vec3 dp1perp = cross(N, dp1);
    vec3 T = dp2perp * duv1.x + dp1perp * duv2.x;
    vec3 B = dp2perp * duv1.y + dp1perp * duv2.y;
    float maxL2 = max(dot(T, T), dot(B, B));
    if (maxL2 < 1e-8) return N;
    float invmax = inversesqrt(maxL2);
    return normalize(T * (invmax * mapN.x) + B * (invmax * mapN.y) + N * mapN.z);
  }

  void main() {
    if (uUnlit != 0) {
      outColor = vec4(uBaseColor * uTint, uOpacity);
      return;
    }
    vec3 baseCol = pow(uBaseColor, vec3(2.2));
    if (uHasTex != 0) {
      vec4 tc = texture(uTex, vUv);
      if (tc.a < 0.35) discard;
      baseCol = pow(max(tc.rgb, vec3(0.0)), vec3(2.2));
    }
    if (uHasDetailAlb != 0) {
      vec3 dAlb = texture(uDetailAlbTex, vUv * uDetailScale).rgb;
      float dm = (uDetailMult > 1.05) ? uDetailMult : 2.0;
      baseCol *= pow(clamp(dAlb * dm, 0.0, 1.85), vec3(2.2));
    }
    baseCol *= uTint;

    vec3 geomN = normalize(vNrm);
    if (!gl_FrontFacing) geomN = -geomN;
    vec3 n = geomN;
    float gloss = 0.42;
    float metal = uMetal;
    vec3 nTS = vec3(0.0, 0.0, 1.0);
    if (uHasNorm != 0) {
      vec4 nm = texture(uNormTex, vUv);
      vec2 nxy = (nm.rg * 2.0 - 1.0) * 0.85;
      nxy.y = -nxy.y;
      float nz = sqrt(max(0.0, 1.0 - dot(nxy, nxy)));
      nTS = vec3(nxy, nz);
      gloss = clamp(nm.b, 0.06, 0.96);
    }
    if (uHasDetailNorm != 0) {
      vec4 dNm = texture(uDetailNormTex, vUv * uDetailScale);
      vec2 dxy = (dNm.rg * 2.0 - 1.0) * 0.90;
      dxy.y = -dxy.y;
      float dz = sqrt(max(0.0, 1.0 - dot(dxy, dxy)));
      nTS = normalize(vec3(nTS.xy + dxy, max(0.05, nTS.z * dz)));
      gloss = clamp(mix(gloss, dNm.b, 0.45), 0.06, 0.96);
    }
    if (uHasNorm != 0 || uHasDetailNorm != 0) {
      n = perturbNormal(geomN, vWorldPos, vUv, nTS);
    }
    if (uHasMetal != 0) {
      metal = clamp(texture(uMetalTex, vUv).r, 0.0, 1.0);
    }

    vec3 v = normalize(uCamPos - vWorldPos);
    vec3 l1 = normalize(vec3(0.55, 0.80, -0.45));
    vec3 l2 = normalize(vec3(-0.65, 0.35, 0.70));
    float d1 = max(dot(n, l1), 0.0);
    float d2 = max(dot(n, l2), 0.0);
    float hemi = 0.14 + 0.07 * n.y;
    vec3 diffCol = baseCol * (1.0 - metal * 0.42);
    vec3 specCol = mix(vec3(0.035), baseCol * 1.10, metal);
    float g2 = gloss * gloss;
    float shininess = mix(24.0, 140.0, g2);
    vec3 h1 = normalize(l1 + v);
    vec3 h2 = normalize(l2 + v);
    float sp1 = pow(max(dot(n, h1), 0.0), shininess) * g2 * 0.85;
    float sp2 = pow(max(dot(n, h2), 0.0), shininess * 0.8) * g2 * 0.30;
    float fres = pow(1.0 - max(dot(n, v), 0.0), 3.0);
    vec3 lin = diffCol * (hemi + d1 * 1.05 + d2 * 0.35) + specCol * (sp1 + sp2) + uRimColor * fres * (uRimBoost * 0.32);
    vec3 mapped = lin / (vec3(1.0) + lin * 0.15);
    vec3 col = pow(clamp(mapped, 0.0, 1.0), vec3(1.0 / 2.2));
    outColor = vec4(col, uOpacity);
  }`;

  const LINE_VS = `#version 300 es
  precision highp float;
  layout(location=0) in vec3 aPos;
  uniform mat4 uViewProj;
  void main() {
    gl_Position = uViewProj * vec4(aPos, 1.0);
  }`;

  const LINE_FS = `#version 300 es
  precision highp float;
  uniform vec4 uColor;
  out vec4 outColor;
  void main() {
    outColor = uColor;
  }`;

  const VFX_MESH_VS = `#version 300 es
  precision highp float;
  layout(location=0) in vec3 aPos;
  layout(location=1) in vec3 aNormal;
  layout(location=4) in vec2 aUv;
  uniform mat4 uViewProj;
  uniform mat4 uModel;
  out vec2 vUv;
  out vec3 vWorldPos;
  out vec3 vLocalDir;
  out vec3 vWorldNormal;
  void main() {
    vUv = aUv;
    vec4 wp = uModel * vec4(aPos, 1.0);
    vWorldPos = wp.xyz;
    vLocalDir = normalize(vec3(aPos.x, 0.0001, aPos.z));
    vec3 nObj = length(aNormal) > 0.01 ? aNormal : vec3(0.0, 1.0, 0.0);
    vWorldNormal = normalize(mat3(uModel) * nObj);
    gl_Position = uViewProj * wp;
  }`;

  const VFX_MESH_FS = `#version 300 es
  precision highp float;
  in vec2 vUv;
  in vec3 vWorldPos;
  in vec3 vLocalDir;
  in vec3 vWorldNormal;
  uniform sampler2D uTex;
  uniform int uHasTex;
  uniform vec3 uColor;
  uniform vec3 uColor2;
  uniform vec2 uUvScroll;
  uniform float uShapeMode;
  uniform float uAlpha;
  uniform vec3 uCamPos;
  out vec4 outColor;
  void main() {
    vec3 tint = mix(uColor, uColor2, clamp(vUv.y, 0.0, 1.0));
    vec3 col = tint;
    float texMask = 0.78;
    if (uHasTex != 0) {
      vec4 tc = texture(uTex, fract(vUv + uUvScroll));
      texMask = clamp(max(tc.a, dot(tc.rgb, vec3(0.38))), 0.0, 1.0);
      col = mix(tint, tc.rgb * tint * 1.25, 0.72);
    }
    float shapeAlpha = 1.0;
    if (uShapeMode < 0.5) {
      vec3 N = normalize(vWorldNormal);
      vec3 V = normalize(uCamPos - vWorldPos);
      float ndv = abs(dot(N, V));
      shapeAlpha = 0.38 + 0.62 * pow(ndv, 0.55);
    } else if (uShapeMode > 0.5 && uShapeMode < 1.5) {
      vec2 toCam = normalize(vec2(uCamPos.x - vWorldPos.x, uCamPos.z - vWorldPos.z) + vec2(1e-5, 0.0));
      vec2 radN = normalize(vec2(vLocalDir.x, vLocalDir.z) + vec2(1e-5, 0.0));
      float fres = pow(abs(dot(radN, toCam)), 1.65);
      float vFade = smoothstep(0.0, 0.10, vUv.y) * (1.0 - smoothstep(0.38, 1.0, vUv.y));
      float streak = 0.62 + 0.24 * sin(vUv.x * 18.84955 + uUvScroll.y * 2.5) + 0.14 * sin(vUv.x * 37.6991 - uUvScroll.y * 4.0);
      shapeAlpha = fres * vFade * streak;
    } else if (uShapeMode >= 1.5 && uShapeMode < 2.5) {
      float r = clamp(vUv.y, 0.0, 1.0);
      shapeAlpha = smoothstep(0.06, 0.62, r) * (1.0 - smoothstep(0.76, 1.0, r));
    } else if (uShapeMode >= 2.5 && uShapeMode < 3.5) {
      float uFade = smoothstep(0.0, 0.30, vUv.x) * (0.35 + 0.65 * clamp(vUv.x, 0.0, 1.0));
      float wFade = sin(clamp(vUv.y, 0.0, 1.0) * 3.14159265);
      shapeAlpha = uFade * wFade;
    } else if (uShapeMode >= 3.5) {
      vec3 N = normalize(vWorldNormal);
      vec3 V = normalize(uCamPos - vWorldPos);
      float ndv = abs(dot(N, V));
      float rim = pow(clamp(1.0 - ndv, 0.0, 1.0), 2.15);
      float wave = 0.65 + 0.35 * sin(vUv.y * 18.84955 + uUvScroll.y * 5.0 + vUv.x * 12.56637);
      shapeAlpha = (0.03 + 0.97 * rim) * wave;
    }
    float a = clamp(texMask * shapeAlpha * uAlpha, 0.0, 1.0);
    if (a < 0.004) discard;
    outColor = vec4(col, a);
  }`;

  const VFX_SPRITE_VS = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 aCorner;
  uniform mat4 uViewProj;
  uniform vec3 uCenter;
  uniform vec3 uRight;
  uniform vec3 uUp;
  uniform float uSize;
  uniform vec2 uScale;
  uniform float uRot;
  uniform vec2 uGrid;
  uniform float uFrame;
  out vec2 vUv;
  out vec2 vQuad;
  void main() {
    float c = cos(uRot), s = sin(uRot);
    vec2 scaled = aCorner * uScale;
    vec2 p = vec2(scaled.x * c - scaled.y * s, scaled.x * s + scaled.y * c);
    vec3 wp = uCenter + (uRight * p.x + uUp * p.y) * uSize;
    float cols = max(1.0, uGrid.x);
    float rows = max(1.0, uGrid.y);
    float fi = floor(mod(max(0.0, uFrame), cols * rows));
    float col = mod(fi, cols);
    float row = floor(fi / cols);
    vUv = (vec2(col, row) + (aCorner * 0.5 + 0.5)) / vec2(cols, rows);
    vQuad = aCorner;
    gl_Position = uViewProj * vec4(wp, 1.0);
  }`;

  const VFX_SPRITE_FS = `#version 300 es
  precision highp float;
  in vec2 vUv;
  in vec2 vQuad;
  uniform sampler2D uTex;
  uniform int uHasTex;
  uniform vec3 uColor;
  uniform float uAlpha;
  out vec4 outColor;
  void main() {
    float r = length(vQuad);
    if (r > 1.0) discard;
    float edgeMask = 1.0 - smoothstep(0.75, 1.0, r);
    if (uHasTex != 0) {
      vec4 tc = texture(uTex, vUv);
      float tLum = clamp(max(tc.a, dot(tc.rgb, vec3(0.38))), 0.0, 1.0);
      vec3 col = mix(uColor, tc.rgb * uColor * 1.32, 0.72);
      float a = clamp(tLum * edgeMask * uAlpha, 0.0, 1.0);
      if (a < 0.004) discard;
      outColor = vec4(col, a);
    } else {
      float spark = exp(-r * r * 6.5);
      vec3 col = uColor * (0.9 + spark * 0.45);
      float a = clamp(spark * edgeMask * uAlpha, 0.0, 1.0);
      if (a < 0.004) discard;
      outColor = vec4(col, a);
    }
  }`;

  const ELEM_RGB = {
    magic: [0.34, 0.82, 1.0],
    fire: [1.0, 0.44, 0.14],
    ltng: [1.0, 0.86, 0.28],
    holy: [1.0, 0.88, 0.46],
    bleed: [0.95, 0.18, 0.24],
    frost: [0.68, 0.92, 1.0],
    poison: [0.46, 0.90, 0.30],
    phys: [0.92, 0.90, 0.84],
  };

  const SLOT_SHADING = {
    head: { color: [0.42, 0.40, 0.42], metal: 0.45 },
    body: { color: [0.38, 0.37, 0.40], metal: 0.42 },
    arms: { color: [0.42, 0.40, 0.42], metal: 0.45 },
    legs: { color: [0.37, 0.36, 0.38], metal: 0.40 },
    shorts: { color: [0.24, 0.23, 0.25], metal: 0.10 },
    skin: { color: [0.76, 0.58, 0.47], metal: 0.0 },
    face: { color: [0.76, 0.58, 0.47], metal: 0.0 },
    weapon: { color: [0.76, 0.74, 0.70], metal: 0.72 },
    mannequin: { color: [0.48, 0.45, 0.42], metal: 0.25 },
  };

  function compileShader(gl, type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      const log = gl.getShaderInfoLog(sh) || "shader compile error";
      gl.deleteShader(sh);
      throw new Error(log);
    }
    return sh;
  }

  function createProgram(gl, vsSrc, fsSrc) {
    const vs = compileShader(gl, gl.VERTEX_SHADER, vsSrc);
    const fs = compileShader(gl, gl.FRAGMENT_SHADER, fsSrc);
    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      const log = gl.getProgramInfoLog(prog) || "program link error";
      gl.deleteProgram(prog);
      throw new Error(log);
    }
    return prog;
  }

  // Procedural fallback mannequin capsule segment bound to a skeleton bone
  function appendBoxBone(pos, nrm, bi, bw, uv, idx, bIdx, p0, p1, rad) {
    const vx = p1[0] - p0[0], vy = p1[1] - p0[1], vz = p1[2] - p0[2];
    const len = Math.hypot(vx, vy, vz) || 1e-4;
    const dx = vx / len, dy = vy / len, dz = vz / len;
    let ux = 0, uy = 1, uz = 0;
    if (Math.abs(dy) > 0.9) { ux = 1; uy = 0; }
    let sx = dy * uz - dz * uy, sy = dz * ux - dx * uz, sz = dx * uy - dy * ux;
    const sl = Math.hypot(sx, sy, sz) || 1;
    sx /= sl; sy /= sl; sz /= sl;
    const tx = sy * dz - sz * dy, ty = sz * dx - sx * dz, tz = sx * dy - sy * dx;

    const ring = [[1, 0], [0, 1], [-1, 0], [0, -1]];
    const corners = [];
    for (let end = 0; end < 2; end++) {
      const c = end === 0 ? p0 : p1;
      for (let k = 0; k < 4; k++) {
        const [rx, ry] = ring[k];
        corners.push([
          c[0] + (sx * rx + tx * ry) * rad,
          c[1] + (sy * rx + ty * ry) * rad,
          c[2] + (sz * rx + tz * ry) * rad,
        ]);
      }
    }
    const quads = [
      [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7],
      [3, 2, 1, 0], [4, 5, 6, 7],
    ];
    for (const q of quads) {
      const a = corners[q[0]], b = corners[q[1]], c = corners[q[2]];
      const e1 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
      const e2 = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
      let nx = e1[1] * e2[2] - e1[2] * e2[1];
      let ny = e1[2] * e2[0] - e1[0] * e2[2];
      let nz = e1[0] * e2[1] - e1[1] * e2[0];
      const nl = Math.hypot(nx, ny, nz) || 1;
      nx = Math.max(-127, Math.min(127, Math.round((nx / nl) * 127)));
      ny = Math.max(-127, Math.min(127, Math.round((ny / nl) * 127)));
      nz = Math.max(-127, Math.min(127, Math.round((nz / nl) * 127)));
      const baseV = pos.length / 3;
      for (const qi of q) {
        const pt = corners[qi];
        pos.push(pt[0], pt[1], pt[2]);
        nrm.push(nx, ny, nz);
        bi.push(bIdx, 0, 0, 0);
        bw.push(255, 0, 0, 0);
        uv.push(0, 0);
      }
      idx.push(baseV, baseV + 1, baseV + 2, baseV, baseV + 2, baseV + 3);
    }
  }

  // Generate low-poly solid capsule triangle vertices for translucent active-hitbox fill
  function buildSolidCapsuleTris(pA, pB, r) {
    let dx = pB[0] - pA[0], dy = pB[1] - pA[1], dz = pB[2] - pA[2];
    const len = Math.hypot(dx, dy, dz) || 1e-4;
    dx /= len; dy /= len; dz /= len;
    let ux = 0, uy = 1, uz = 0;
    if (Math.abs(dy) > 0.9) { ux = 1; uy = 0; }
    let sx = dy * uz - dz * uy, sy = dz * ux - dx * uz, sz = dx * uy - dy * ux;
    const sl = Math.hypot(sx, sy, sz) || 1;
    sx /= sl; sy /= sl; sz /= sl;
    const tx = sy * dz - sz * dy, ty = sz * dx - sx * dz, tz = sx * dy - sy * dx;

    const seg = 14;
    const rings = [];
    // Bottom hemisphere (-dx), cylinder, top hemisphere (+dx)
    const capSteps = 3;
    for (let k = capSteps; k >= 0; k--) {
      const th = (k / capSteps) * (Math.PI * 0.5);
      rings.push({ c: pA, dOff: -Math.sin(th) * r, rad: Math.cos(th) * r });
    }
    for (let k = 0; k <= capSteps; k++) {
      const th = (k / capSteps) * (Math.PI * 0.5);
      rings.push({ c: pB, dOff: Math.sin(th) * r, rad: Math.cos(th) * r });
    }

    const ringPts = rings.map((rg) => {
      const arr = [];
      for (let i = 0; i <= seg; i++) {
        const a = (i / seg) * Math.PI * 2;
        const ca = Math.cos(a), sa = Math.sin(a);
        arr.push([
          rg.c[0] + dx * rg.dOff + (sx * ca + tx * sa) * rg.rad,
          rg.c[1] + dy * rg.dOff + (sy * ca + ty * sa) * rg.rad,
          rg.c[2] + dz * rg.dOff + (sz * ca + tz * sa) * rg.rad,
        ]);
      }
      return arr;
    });

    const out = [];
    for (let ri = 0; ri + 1 < ringPts.length; ri++) {
      const r0 = ringPts[ri], r1 = ringPts[ri + 1];
      for (let i = 0; i < seg; i++) {
        const a = r0[i], b = r0[i + 1], c = r1[i + 1], d = r1[i];
        out.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
        out.push(a[0], a[1], a[2], c[0], c[1], c[2], d[0], d[1], d[2]);
      }
    }
    return new Float32Array(out);
  }

  class Sweeps3DRenderer {
    constructor(canvas) {
      this.canvas = canvas;
      this.gl = null;
      this.error = null;
      this.meshProg = null;
      this.lineProg = null;
      this.gridVao = null;
      this.gridCount = 0;
      this.dynLineVao = null;
      this.dynLineVbo = null;
      this.solidCapVao = null;
      this.solidCapVbo = null;
      this.skeleton = null;
      this.boneMap = {};
      this.refWorld = [];
      this.refInv = [];
      this.skinMats = new Float32Array(MAX_BONES * 16);
      this.enemySkinMats = new Float32Array(MAX_BONES * 16);
      this.idleSkinMats = new Float32Array(MAX_BONES * 16);
      this._scanTmpSkin = new Float32Array(MAX_BONES * 16);
      this.animWorld = [];
      this._evalTmpWorld = [];
      this._scanTmpWorld = [];
      this.clip = null;
      this.idleClip = null;
      this._blendState = null;
      this._enemyReact = {
        active: false,
        clip: null,
        curF: 0,
        fromClip: null,
        fromF: 0,
        blendF: 0,
        blendDur: 6,
        kbCur: 0,
        kbStart: 0,
        kbTarget: 0,
        kbT: 0,
        kbDur: 14,
        dmgLv: 1,
        hitFlashF: 0,
        triggeredKey: "",
        triggeredKeys: new Set(),
        impactPt: null,
        returningToIdle: false,
      };
      this.reactionMap = {};
      this.reactionClips = {};
      this._hitScanCache = null;
      this._da3dCache = null;
      this._bulletSimCache = null;
      this.t60 = 0;
      this.charGpuParts = [];
      this.enemyGpuParts = [];
      this.wepGpuParts = [];
      this.wepGpuPart = null;
      this.fallbackBodyGpu = null;
      this.fallbackWepGpu = null;
      this.wepDummies = null;
      this.moveMeta = null;
      this.evalRes = null;
      this.opts = {
        showHitbox: true, showTrail: true, showGhost: true, showEnemy: true, showBulletVfx: true,
        previewTurn: false, turnMode: "straight", turnRule: "faster", pairedWeapon: false,
        isAowMode: false, aowGrip: "2H", playing: false,
      };
      this.cam = { yaw: 0.62, pitch: 0.34, dist: 4.1, target: [0, 0.92, -0.75] };
      this.anisoExt = null;
      this.maxAniso = 1;
      this._texPool = new Map();
      this.vfxMeta = {};
      this.vfxMeshes = new Map();
      this.vfxTexs = new Map();
      this.vfxMeshProg = null;
      this.vfxSpriteProg = null;
      this.vfxQuadVao = null;
      this.vfxQuadVbo = null;
      this.uVfxMesh = null;
      this.uVfxSprite = null;
      this.isInit = false;
      this._ro = null;

      for (let i = 0; i < MAX_BONES; i++) {
        const id = m4Identity();
        this.skinMats.set(id, i * 16);
        this.enemySkinMats.set(id, i * 16);
        this.idleSkinMats.set(id, i * 16);
      }
    }

    init() {
      if (this.isInit) return Boolean(this.gl);
      this.isInit = true;
      try {
        const gl = this.canvas.getContext("webgl2", { antialias: true, alpha: true, preserveDrawingBuffer: false });
        if (!gl) {
          this.error = "WebGL2 unavailable";
          return false;
        }
        this.gl = gl;
        this.anisoExt = gl.getExtension("EXT_texture_filter_anisotropic") ||
          gl.getExtension("WEBKIT_EXT_texture_filter_anisotropic") ||
          gl.getExtension("MOZ_EXT_texture_filter_anisotropic");
        this.maxAniso = this.anisoExt
          ? Math.min(16, gl.getParameter(this.anisoExt.MAX_TEXTURE_MAX_ANISOTROPY_EXT) || 4)
          : 1;
        this.meshProg = createProgram(gl, MESH_VS, MESH_FS);
        this.lineProg = createProgram(gl, LINE_VS, LINE_FS);
        this.uMesh = {
          viewProj: gl.getUniformLocation(this.meshProg, "uViewProj"),
          model: gl.getUniformLocation(this.meshProg, "uModel"),
          bones: gl.getUniformLocation(this.meshProg, "uBones[0]"),
          skinned: gl.getUniformLocation(this.meshProg, "uSkinned"),
          tex: gl.getUniformLocation(this.meshProg, "uTex"),
          normTex: gl.getUniformLocation(this.meshProg, "uNormTex"),
          metalTex: gl.getUniformLocation(this.meshProg, "uMetalTex"),
          detailAlbTex: gl.getUniformLocation(this.meshProg, "uDetailAlbTex"),
          detailNormTex: gl.getUniformLocation(this.meshProg, "uDetailNormTex"),
          hasTex: gl.getUniformLocation(this.meshProg, "uHasTex"),
          hasNorm: gl.getUniformLocation(this.meshProg, "uHasNorm"),
          hasMetal: gl.getUniformLocation(this.meshProg, "uHasMetal"),
          hasDetailAlb: gl.getUniformLocation(this.meshProg, "uHasDetailAlb"),
          hasDetailNorm: gl.getUniformLocation(this.meshProg, "uHasDetailNorm"),
          detailScale: gl.getUniformLocation(this.meshProg, "uDetailScale"),
          detailMult: gl.getUniformLocation(this.meshProg, "uDetailMult"),
          camPos: gl.getUniformLocation(this.meshProg, "uCamPos"),
          baseColor: gl.getUniformLocation(this.meshProg, "uBaseColor"),
          tint: gl.getUniformLocation(this.meshProg, "uTint"),
          metal: gl.getUniformLocation(this.meshProg, "uMetal"),
          rimBoost: gl.getUniformLocation(this.meshProg, "uRimBoost"),
          rimColor: gl.getUniformLocation(this.meshProg, "uRimColor"),
          opacity: gl.getUniformLocation(this.meshProg, "uOpacity"),
          unlit: gl.getUniformLocation(this.meshProg, "uUnlit"),
        };
        this.uLine = {
          viewProj: gl.getUniformLocation(this.lineProg, "uViewProj"),
          color: gl.getUniformLocation(this.lineProg, "uColor"),
        };
        this.vfxMeshProg = createProgram(gl, VFX_MESH_VS, VFX_MESH_FS);
        this.uVfxMesh = {
          viewProj: gl.getUniformLocation(this.vfxMeshProg, "uViewProj"),
          model: gl.getUniformLocation(this.vfxMeshProg, "uModel"),
          tex: gl.getUniformLocation(this.vfxMeshProg, "uTex"),
          hasTex: gl.getUniformLocation(this.vfxMeshProg, "uHasTex"),
          color: gl.getUniformLocation(this.vfxMeshProg, "uColor"),
          color2: gl.getUniformLocation(this.vfxMeshProg, "uColor2"),
          uvScroll: gl.getUniformLocation(this.vfxMeshProg, "uUvScroll"),
          shapeMode: gl.getUniformLocation(this.vfxMeshProg, "uShapeMode"),
          alpha: gl.getUniformLocation(this.vfxMeshProg, "uAlpha"),
          camPos: gl.getUniformLocation(this.vfxMeshProg, "uCamPos"),
        };
        this.vfxSpriteProg = createProgram(gl, VFX_SPRITE_VS, VFX_SPRITE_FS);
        this.uVfxSprite = {
          viewProj: gl.getUniformLocation(this.vfxSpriteProg, "uViewProj"),
          center: gl.getUniformLocation(this.vfxSpriteProg, "uCenter"),
          right: gl.getUniformLocation(this.vfxSpriteProg, "uRight"),
          up: gl.getUniformLocation(this.vfxSpriteProg, "uUp"),
          size: gl.getUniformLocation(this.vfxSpriteProg, "uSize"),
          scale: gl.getUniformLocation(this.vfxSpriteProg, "uScale"),
          rot: gl.getUniformLocation(this.vfxSpriteProg, "uRot"),
          grid: gl.getUniformLocation(this.vfxSpriteProg, "uGrid"),
          frame: gl.getUniformLocation(this.vfxSpriteProg, "uFrame"),
          tex: gl.getUniformLocation(this.vfxSpriteProg, "uTex"),
          hasTex: gl.getUniformLocation(this.vfxSpriteProg, "uHasTex"),
          color: gl.getUniformLocation(this.vfxSpriteProg, "uColor"),
          alpha: gl.getUniformLocation(this.vfxSpriteProg, "uAlpha"),
        };
        this.vfxQuadVao = gl.createVertexArray();
        this.vfxQuadVbo = gl.createBuffer();
        gl.bindVertexArray(this.vfxQuadVao);
        gl.bindBuffer(gl.ARRAY_BUFFER, this.vfxQuadVbo);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1]), gl.STATIC_DRAW);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
        gl.bindVertexArray(null);
        this._buildVfxShapeBuffers();
        this._buildGridBuffers();

        this.dynLineVao = gl.createVertexArray();
        this.dynLineVbo = gl.createBuffer();
        gl.bindVertexArray(this.dynLineVao);
        gl.bindBuffer(gl.ARRAY_BUFFER, this.dynLineVbo);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
        gl.bindVertexArray(null);

        this.solidCapVao = gl.createVertexArray();
        this.solidCapVbo = gl.createBuffer();
        gl.bindVertexArray(this.solidCapVao);
        gl.bindBuffer(gl.ARRAY_BUFFER, this.solidCapVbo);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
        gl.vertexAttrib3f(1, 0, 1, 0);
        gl.vertexAttrib4f(2, 0, 0, 0, 0);
        gl.vertexAttrib4f(3, 1, 0, 0, 0);
        gl.vertexAttrib2f(4, 0, 0);
        gl.bindVertexArray(null);

        this._bindPointerControls();
        if (typeof ResizeObserver !== "undefined") {
          this._ro = new ResizeObserver(() => this.render());
          this._ro.observe(this.canvas);
        }
        return true;
      } catch (err) {
        this.error = String(err);
        this.gl = null;
        return false;
      }
    }

    _buildVfxShapeBuffers() {
      const gl = this.gl;
      const makeMeshVao = (posList, uvList, idxList) => {
        const vao = gl.createVertexArray();
        gl.bindVertexArray(vao);
        const pb = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, pb);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(posList), gl.STATIC_DRAW);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
        const ub = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, ub);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(uvList), gl.STATIC_DRAW);
        gl.enableVertexAttribArray(4);
        gl.vertexAttribPointer(4, 2, gl.FLOAT, false, 0, 0);
        gl.disableVertexAttribArray(1);
        gl.vertexAttrib3f(1, 0, 1, 0);
        const ib = gl.createBuffer();
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(idxList), gl.STATIC_DRAW);
        gl.bindVertexArray(null);
        return { vao, count: idxList.length, idxType: gl.UNSIGNED_SHORT };
      };

      // 1. Open vertical light pillar cylinder (radius 1.0, y in [0..1])
      const pPos = [], pUv = [], pIdx = [];
      const pSeg = 24;
      for (let i = 0; i <= pSeg; i++) {
        const u = i / pSeg;
        const th = u * Math.PI * 2;
        const cx = Math.cos(th), cz = Math.sin(th);
        pPos.push(cx, 0.0, cz, cx * 0.72, 1.0, cz * 0.72);
        pUv.push(u, 0.0, u, 1.0);
      }
      for (let i = 0; i < pSeg; i++) {
        const a = i * 2, b = a + 1, c = a + 2, d = a + 3;
        pIdx.push(a, c, b, b, c, d);
      }
      this.vfxPillarMesh = makeMeshVao(pPos, pUv, pIdx);

      // 2. Ground shockwave annular ring (r in [0.22..1.0], y = 0)
      const rPos = [], rUv = [], rIdx = [];
      const rSeg = 28;
      for (let i = 0; i <= rSeg; i++) {
        const u = i / rSeg;
        const th = u * Math.PI * 2;
        const cx = Math.cos(th), cz = Math.sin(th);
        rPos.push(cx * 0.22, 0.0, cz * 0.22, cx, 0.0, cz);
        rUv.push(u, 0.0, u, 1.0);
      }
      for (let i = 0; i < rSeg; i++) {
        const a = i * 2, b = a + 1, c = a + 2, d = a + 3;
        rIdx.push(a, c, b, b, c, d);
      }
      this.vfxRingMesh = makeMeshVao(rPos, rUv, rIdx);

      // 3. Dynamic swept blade ribbon buffer (interleaved [x,y,z,u,v])
      this.vfxRibbonVao = gl.createVertexArray();
      this.vfxRibbonVbo = gl.createBuffer();
      gl.bindVertexArray(this.vfxRibbonVao);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.vfxRibbonVbo);
      gl.bufferData(gl.ARRAY_BUFFER, 24 * 5 * 4, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 20, 0);
      gl.enableVertexAttribArray(4);
      gl.vertexAttribPointer(4, 2, gl.FLOAT, false, 20, 12);
      gl.disableVertexAttribArray(1);
      gl.vertexAttrib3f(1, 0, 1, 0);
      gl.bindVertexArray(null);
    }

    _buildGridBuffers() {
      const gl = this.gl;
      const pts = [];
      for (const rad of [1.0, 2.0, 3.0]) {
        const seg = 48;
        for (let i = 0; i < seg; i++) {
          const a0 = (i / seg) * Math.PI * 2;
          const a1 = ((i + 1) / seg) * Math.PI * 2;
          pts.push(Math.cos(a0) * rad, 0.002, Math.sin(a0) * rad);
          pts.push(Math.cos(a1) * rad, 0.002, Math.sin(a1) * rad);
        }
      }
      for (let g = -3; g <= 3; g++) {
        pts.push(g, 0.0, -3.5, g, 0.0, 2.5);
        pts.push(-3.0, 0.0, g, 3.0, 0.0, g);
      }
      pts.push(0, 0.005, 0, 0, 0.005, -2.8);
      pts.push(0, 0.005, -2.8, -0.14, 0.005, -2.55);
      pts.push(0, 0.005, -2.8, 0.14, 0.005, -2.55);

      const arr = new Float32Array(pts);
      this.gridCount = arr.length / 3;
      this.gridVao = gl.createVertexArray();
      const vbo = gl.createBuffer();
      gl.bindVertexArray(this.gridVao);
      gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
      gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      gl.bindVertexArray(null);
    }

    _bindPointerControls() {
      let dragMode = null;
      let lastX = 0, lastY = 0;
      const c = this.canvas;
      c.addEventListener("contextmenu", (e) => e.preventDefault());
      c.addEventListener("pointerdown", (e) => {
        c.setPointerCapture(e.pointerId);
        lastX = e.clientX;
        lastY = e.clientY;
        dragMode = (e.button === 2 || e.shiftKey || e.button === 1) ? "pan" : "orbit";
      });
      c.addEventListener("pointermove", (e) => {
        if (!dragMode) return;
        const dx = e.clientX - lastX;
        const dy = e.clientY - lastY;
        lastX = e.clientX;
        lastY = e.clientY;
        if (dragMode === "orbit") {
          this.cam.yaw += dx * 0.009;
          this.cam.pitch = Math.max(-0.4, Math.min(1.48, this.cam.pitch + dy * 0.009));
        } else {
          const sp = this.cam.dist * 0.0018;
          const cy = Math.cos(this.cam.yaw), sy = Math.sin(this.cam.yaw);
          this.cam.target[0] -= (cy * dx) * sp;
          this.cam.target[2] -= (-sy * dx) * sp;
          this.cam.target[1] = Math.max(0.0, Math.min(2.5, this.cam.target[1] + dy * sp));
        }
        this.render();
      });
      const endDrag = () => { dragMode = null; };
      c.addEventListener("pointerup", endDrag);
      c.addEventListener("pointercancel", endDrag);
      c.addEventListener("wheel", (e) => {
        e.preventDefault();
        const factor = e.deltaY > 0 ? 1.1 : 0.91;
        this.cam.dist = Math.max(1.4, Math.min(10.0, this.cam.dist * factor));
        this.render();
      }, { passive: false });
    }

    setCameraPreset(preset) {
      if (preset === "top") {
        this.cam = { yaw: 0.0, pitch: 1.46, dist: 4.5, target: [0, 0.2, -0.85] };
      } else if (preset === "side") {
        this.cam = { yaw: Math.PI * 0.5, pitch: 0.16, dist: 4.1, target: [0, 0.92, -0.75] };
      } else {
        this.cam = { yaw: 0.62, pitch: 0.34, dist: 4.1, target: [0, 0.92, -0.75] };
      }
      this.render();
    }

    _computeFrameSkinMatsFromBytes(bytes, outSkinMats, outWorldOpt, isI16 = false) {
      const sk = this.skeleton;
      if (!sk || !bytes || !bytes.length) return;
      const n = sk.bones.length;
      const nt = sk.transBoneIndices.length;
      const qBytes = isI16 ? 8 : 4;
      const i8 = new Int8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      const tMap = {};
      for (let ti = 0; ti < nt; ti++) {
        const bi = sk.transBoneIndices[ti];
        const tOff = n * qBytes + ti * 6;
        tMap[bi] = [
          dv.getInt16(tOff, true) / 2000.0,
          dv.getInt16(tOff + 2, true) / 2000.0,
          dv.getInt16(tOff + 4, true) / 2000.0,
        ];
      }
      const loc = new Float32Array(16);
      const skM = new Float32Array(16);
      const worlds = outWorldOpt || new Array(n).fill(null).map(() => new Float32Array(16));
      for (let i = 0; i < n; i++) {
        let qx, qy, qz, qw;
        if (isI16) {
          const q = i * 8;
          qx = dv.getInt16(q, true) / 32767.0;
          qy = dv.getInt16(q + 2, true) / 32767.0;
          qz = dv.getInt16(q + 4, true) / 32767.0;
          qw = dv.getInt16(q + 6, true) / 32767.0;
        } else {
          const q = i * 4;
          qx = i8[q] / 127; qy = i8[q + 1] / 127; qz = i8[q + 2] / 127; qw = i8[q + 3] / 127;
        }
        const ql = Math.hypot(qx, qy, qz, qw) || 1;
        qx /= ql; qy /= ql; qz /= ql; qw /= ql;
        const tr = tMap[i] || sk.refTrans[i];
        m4FromQuatTrans(qx, qy, qz, qw, tr[0], tr[1], tr[2], loc);
        const p = sk.parents[i];
        if (p >= 0) m4Mul(worlds[p], loc, worlds[i]);
        else worlds[i].set(loc);
        m4Mul(worlds[i], this.refInv[i], skM);
        outSkinMats.set(skM, i * 16);
      }
    }

    _buildClipObj(hkx, frameCount, fps, total60, rawBytes, isI16) {
      const n = this.skeleton ? this.skeleton.bones.length : 0;
      const nt = this.skeleton ? this.skeleton.transBoneIndices.length : 0;
      const qBytes = isI16 ? 8 : 4;
      return {
        hkx: hkx || "",
        frameCount: frameCount || 1,
        fps: fps || 30,
        total60: total60 || 1,
        nb: n,
        nt,
        isI16: Boolean(isI16),
        qBytes,
        stride: n * qBytes + nt * 6,
        i8: new Int8Array(rawBytes.buffer, rawBytes.byteOffset, rawBytes.byteLength),
        dv: new DataView(rawBytes.buffer, rawBytes.byteOffset, rawBytes.byteLength),
      };
    }

    setSkeleton(skel) {
      if (!skel || !skel.ok || !Array.isArray(skel.bones)) return;
      this.skeleton = skel;
      this.boneMap = {};
      skel.bones.forEach((nm, i) => { this.boneMap[nm] = i; });
      const n = skel.bones.length;
      const isI16 = skel.quatFmt === "i16";
      this.refWorld = new Array(n);
      this.refInv = new Array(n);
      this.animWorld = new Array(n);
      this._evalTmpWorld = new Array(n);
      this._scanTmpWorld = new Array(n);
      for (let i = 0; i < n; i++) {
        const rt = skel.refTrans[i], rr = skel.refRot[i];
        const loc = m4FromQuatTrans(rr[0], rr[1], rr[2], rr[3], rt[0], rt[1], rt[2]);
        const p = skel.parents[i];
        this.refWorld[i] = p >= 0 ? m4Mul(this.refWorld[p], loc) : loc;
        this.refInv[i] = m4InvertRigid(this.refWorld[i]);
        this.animWorld[i] = new Float32Array(this.refWorld[i]);
        this._evalTmpWorld[i] = new Float32Array(this.refWorld[i]);
        this._scanTmpWorld[i] = new Float32Array(this.refWorld[i]);
      }
      if (skel.idleFrameB64) {
        const idleBytes = b64ToBytes(skel.idleFrameB64);
        this.idleClip = this._buildClipObj("idle", 1, 30, 1, idleBytes, isI16);
        this._computeFrameSkinMatsFromBytes(idleBytes, this.idleSkinMats, null, isI16);
      } else {
        this.idleClip = null;
        for (let i = 0; i < MAX_BONES; i++) this.idleSkinMats.set(m4Identity(), i * 16);
      }
      this.enemySkinMats.set(this.idleSkinMats);
      this.reactionMap = (skel.reactionMap && typeof skel.reactionMap === "object") ? skel.reactionMap : {};
      this.reactionClips = {};
      if (skel.reactionData && typeof skel.reactionData === "object") {
        for (const [hk, rc] of Object.entries(skel.reactionData)) {
          if (!rc || !rc.dataB64) continue;
          const raw = b64ToBytes(rc.dataB64);
          const rcI16 = rc.quatFmt ? (rc.quatFmt === "i16") : isI16;
          this.reactionClips[hk] = this._buildClipObj(rc.hkx || hk, rc.frameCount, rc.fps || 30, rc.total60Frames || 1, raw, rcI16);
        }
      }
      this.resetEnemyReaction();
      this._hitScanCache = null;
      this._da3dCache = null;
      this._bulletSimCache = null;
      this._buildFallbackMannequin();
      this.evaluatePose(this.t60);
    }

    _uploadMeshPart(part, sharedTextures) {
      const gl = this.gl;
      if (!gl || !part || !part.vertCount || !part.triCount) return null;
      const posArr = b64ToBytes(part.posB64);
      const nrmArr = b64ToBytes(part.nrmB64);
      const biArr = b64ToBytes(part.biB64);
      const bwArr = b64ToBytes(part.bwB64);
      const uvArr = part.uvB64 ? b64ToBytes(part.uvB64) : new Uint8Array(part.vertCount * 8);
      const idxArr = b64ToBytes(part.idxB64);

      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      const buffers = [];
      const bindAttr = (loc, data, size, type, normalized) => {
        const b = gl.createBuffer();
        buffers.push(b);
        gl.bindBuffer(gl.ARRAY_BUFFER, b);
        gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, size, type, normalized, 0, 0);
      };
      bindAttr(0, posArr, 3, gl.FLOAT, false);
      bindAttr(1, nrmArr, 3, gl.BYTE, true);
      bindAttr(2, biArr, 4, gl.UNSIGNED_BYTE, false);
      bindAttr(3, bwArr, 4, gl.UNSIGNED_BYTE, true);
      bindAttr(4, uvArr, 2, gl.FLOAT, false);

      const ib = gl.createBuffer();
      buffers.push(ib);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idxArr, gl.STATIC_DRAW);
      gl.bindVertexArray(null);

      const resolveTex = (kField, uField) => {
        const k = part[kField] || "";
        const url = (sharedTextures && k && sharedTextures[k]) || part[uField] || "";
        if (!url) return null;
        return this._getOrLoadPooledTexture(k, url);
      };

      const dScale = Array.isArray(part.detailScale) && part.detailScale.length >= 2
        ? [Number(part.detailScale[0]) || 1.0, Number(part.detailScale[1]) || 1.0]
        : [1.0, 1.0];

      return {
        vao,
        buffers,
        texEnt: resolveTex("texKey", "texDataUrl"),
        normEnt: resolveTex("nmKey", "nmDataUrl"),
        metalEnt: resolveTex("metalKey", "metalDataUrl"),
        detailAlbEnt: resolveTex("detailAlbKey", "detailAlbUrl"),
        detailNormEnt: resolveTex("detailNrmKey", "detailNrmUrl"),
        detailScale: dScale,
        detailMult: Number(part.detailMult) || 1.0,
        count: part.triCount * 3,
        idxType: part.idx32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
        skinned: Boolean(part.skinned),
        bodySkinned: Boolean(part.bodySkinned),
        slot: part.slot || "body",
        dummies: part.dummies || null,
      };
    }

    _getOrLoadPooledTexture(poolKey, url) {
      if (!url || !this.gl) return null;
      if (poolKey && this._texPool.has(poolKey)) {
        return this._texPool.get(poolKey);
      }
      const gl = this.gl;
      const ent = { key: poolKey || "", tex: null, ready: false, unpooled: !poolKey };
      if (poolKey) this._texPool.set(poolKey, ent);
      const img = new Image();
      img.onload = () => {
        if (!this.gl || ent.disposed) return;
        const t = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, t);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, 0);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        if (this.anisoExt && this.maxAniso > 1) {
          gl.texParameterf(gl.TEXTURE_2D, this.anisoExt.TEXTURE_MAX_ANISOTROPY_EXT, this.maxAniso);
        }
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.bindTexture(gl.TEXTURE_2D, null);
        ent.tex = t;
        ent.ready = true;
        this.render();
      };
      img.src = url;
      return ent;
    }

    setVfxMeta(meta) {
      this.vfxMeta = (meta && typeof meta === "object") ? meta : {};
    }

    addVfxAssets(pack) {
      if (!pack || !this.init()) return;
      const gl = this.gl;
      if (pack.meshes && typeof pack.meshes === "object") {
        for (const [stem, m] of Object.entries(pack.meshes)) {
          if (!m || !m.vertCount || !m.triCount || this.vfxMeshes.has(stem)) continue;
          const posArr = b64ToBytes(m.posB64);
          const posF = new Float32Array(posArr.buffer, posArr.byteOffset, m.vertCount * 3);
          const center = Array.isArray(m.center) ? m.center : [0, 0, 0];
          const size = Array.isArray(m.size) ? m.size : [1, 1, 1];
          const minDim = Math.min(size[0], size[1], size[2]);
          const maxDim = Math.max(size[0], size[1], size[2], 0.01);
          let rSum = 0;
          const rs = new Float32Array(m.vertCount);
          for (let vi = 0; vi < m.vertCount; vi++) {
            const dx = posF[vi * 3] - center[0];
            const dy = posF[vi * 3 + 1] - center[1];
            const dz = posF[vi * 3 + 2] - center[2];
            const d = Math.hypot(dx, dy, dz);
            rs[vi] = d;
            rSum += d;
          }
          const rMean = rSum / Math.max(1, m.vertCount);
          let rVar = 0;
          for (let vi = 0; vi < m.vertCount; vi++) {
            const dr = rs[vi] - rMean;
            rVar += dr * dr;
          }
          const rStd = Math.sqrt(rVar / Math.max(1, m.vertCount)) / Math.max(1e-4, rMean);
          const isShell = m.triCount >= 160 && (minDim / maxDim) >= 0.42 && rStd <= 0.36;
          let nrmArr;
          if (m.nrmB64) {
            nrmArr = b64ToBytes(m.nrmB64);
          } else {
            const nf = new Float32Array(m.vertCount * 3);
            for (let vi = 0; vi < m.vertCount; vi++) {
              const dx = posF[vi * 3] - center[0];
              const dy = posF[vi * 3 + 1] - center[1];
              const dz = posF[vi * 3 + 2] - center[2];
              const l = Math.hypot(dx, dy, dz) || 1;
              nf[vi * 3] = dx / l;
              nf[vi * 3 + 1] = dy / l;
              nf[vi * 3 + 2] = dz / l;
            }
            nrmArr = nf;
          }
          const uvArr = m.uvB64 ? b64ToBytes(m.uvB64) : new Uint8Array(m.vertCount * 8);
          const idxArr = b64ToBytes(m.idxB64);
          const vao = gl.createVertexArray();
          gl.bindVertexArray(vao);
          const pb = gl.createBuffer();
          gl.bindBuffer(gl.ARRAY_BUFFER, pb);
          gl.bufferData(gl.ARRAY_BUFFER, posArr, gl.STATIC_DRAW);
          gl.enableVertexAttribArray(0);
          gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
          const nb = gl.createBuffer();
          gl.bindBuffer(gl.ARRAY_BUFFER, nb);
          gl.bufferData(gl.ARRAY_BUFFER, nrmArr, gl.STATIC_DRAW);
          gl.enableVertexAttribArray(1);
          gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 0, 0);
          const ub = gl.createBuffer();
          gl.bindBuffer(gl.ARRAY_BUFFER, ub);
          gl.bufferData(gl.ARRAY_BUFFER, uvArr, gl.STATIC_DRAW);
          gl.enableVertexAttribArray(4);
          gl.vertexAttribPointer(4, 2, gl.FLOAT, false, 0, 0);
          const ib = gl.createBuffer();
          gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib);
          gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idxArr, gl.STATIC_DRAW);
          gl.bindVertexArray(null);
          this.vfxMeshes.set(stem, {
            vao,
            buffers: [pb, nb, ub, ib],
            count: m.triCount * 3,
            idxType: m.idx32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
            maxExt: Number(m.maxExt) || 1.0,
            center,
            isShell,
          });
        }
      }
      if (pack.textures && typeof pack.textures === "object") {
        for (const [stem, url] of Object.entries(pack.textures)) {
          if (!url || this.vfxTexs.has(stem)) continue;
          const ent = this._getOrLoadPooledTexture(`vfx_${stem}`, url);
          if (ent) this.vfxTexs.set(stem, ent);
        }
      }
      this.render();
    }

    _disposeGpuList(list) {
      const gl = this.gl;
      if (!gl || !list) return;
      for (const item of list) {
        if (!item) continue;
        item.disposed = true;
        for (const ek of ["texEnt", "normEnt", "metalEnt", "detailAlbEnt", "detailNormEnt"]) {
          const ent = item[ek];
          if (ent && ent.unpooled) {
            ent.disposed = true;
            if (ent.tex) gl.deleteTexture(ent.tex);
          }
        }
        if (item.tex) gl.deleteTexture(item.tex);
        if (item.normTex) gl.deleteTexture(item.normTex);
        if (item.metalTex) gl.deleteTexture(item.metalTex);
        if (item.vao) gl.deleteVertexArray(item.vao);
        for (const b of (item.buffers || [])) gl.deleteBuffer(b);
      }
    }

    _buildFallbackMannequin() {
      if (!this.gl || !this.skeleton) return;
      this._disposeGpuList([this.fallbackBodyGpu, this.fallbackWepGpu]);
      const bm = this.boneMap;
      const wt = this.refWorld;
      const gp = (nm) => {
        const i = bm[nm];
        return i !== undefined ? [wt[i][12], wt[i][13], wt[i][14]] : [0, 1, 0];
      };
      const pos = [], nrm = [], bi = [], bw = [], uv = [], idx = [];
      const addSeg = (nA, nB, rad) => {
        if (bm[nA] === undefined || bm[nB] === undefined) return;
        appendBoxBone(pos, nrm, bi, bw, uv, idx, bm[nA], gp(nA), gp(nB), rad);
      };
      addSeg("Pelvis", "Spine", 0.13);
      addSeg("Spine", "Spine2", 0.14);
      addSeg("Spine2", "Head", 0.08);
      if (bm["Head"] !== undefined) {
        const hp = gp("Head");
        appendBoxBone(pos, nrm, bi, bw, uv, idx, bm["Head"], [hp[0], hp[1] - 0.02, hp[2]], [hp[0], hp[1] + 0.17, hp[2]], 0.095);
      }
      for (const s of ["L_", "R_"]) {
        addSeg(`${s}UpperArm`, `${s}Forearm`, 0.055);
        addSeg(`${s}Forearm`, `${s}Hand`, 0.045);
        addSeg(`${s}Thigh`, `${s}Calf`, 0.075);
        addSeg(`${s}Calf`, `${s}Foot`, 0.058);
      }
      const mkGpu = (p, n, bIdx, bWgt, uvs, tr, skinned, slot) => {
        const gl = this.gl;
        const vao = gl.createVertexArray();
        gl.bindVertexArray(vao);
        const buffers = [];
        const addB = (loc, typed, sz, ty, norm) => {
          const b = gl.createBuffer();
          buffers.push(b);
          gl.bindBuffer(gl.ARRAY_BUFFER, b);
          gl.bufferData(gl.ARRAY_BUFFER, typed, gl.STATIC_DRAW);
          gl.enableVertexAttribArray(loc);
          gl.vertexAttribPointer(loc, sz, ty, norm, 0, 0);
        };
        addB(0, new Float32Array(p), 3, gl.FLOAT, false);
        addB(1, new Int8Array(n), 3, gl.BYTE, true);
        addB(2, new Uint8Array(bIdx), 4, gl.UNSIGNED_BYTE, false);
        addB(3, new Uint8Array(bWgt), 4, gl.UNSIGNED_BYTE, true);
        addB(4, new Float32Array(uvs), 2, gl.FLOAT, false);
        const ib = gl.createBuffer();
        buffers.push(ib);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(tr), gl.STATIC_DRAW);
        gl.bindVertexArray(null);
        return { vao, buffers, tex: null, texReady: false, count: tr.length, idxType: gl.UNSIGNED_SHORT, skinned, slot, dummies: null };
      };
      this.fallbackBodyGpu = mkGpu(pos, nrm, bi, bw, uv, idx, true, "mannequin");

      const wp = [], wn = [], wbi = [], wbw = [], wuv = [], wi = [];
      appendBoxBone(wp, wn, wbi, wbw, wuv, wi, 0, [0, 0.05, 0], [0, -1.25, 0], 0.032);
      appendBoxBone(wp, wn, wbi, wbw, wuv, wi, 0, [-0.12, -0.22, 0], [0.12, -0.22, 0], 0.02);
      this.fallbackWepGpu = mkGpu(wp, wn, wbi, wbw, wuv, wi, false, "weapon");
    }

    setModels(charParts, wepPart, enemyParts, wepExtraParts, sharedTextures) {
      if (!this.init()) return;
      this._disposeGpuList(this.charGpuParts);
      this._disposeGpuList(this.enemyGpuParts);
      this._disposeGpuList(this.wepGpuParts);
      const texMap = sharedTextures && typeof sharedTextures === "object" ? sharedTextures : null;
      this.charGpuParts = (charParts || []).map((p) => this._uploadMeshPart(p, texMap)).filter(Boolean);
      this.enemyGpuParts = Array.isArray(enemyParts) && enemyParts.length
        ? enemyParts.map((p) => this._uploadMeshPart(p, texMap)).filter(Boolean)
        : [];
      const rawWeps = (wepPart ? [wepPart] : []).concat(Array.isArray(wepExtraParts) ? wepExtraParts : []);
      this.wepGpuParts = rawWeps.map((p) => this._uploadMeshPart(p, texMap)).filter(Boolean);
      this.wepGpuPart = this.wepGpuParts[0] || null;
      this.wepDummies = (wepPart && wepPart.dummies) || null;
      if (this._texPool.size > 128) {
        const activeKeys = new Set();
        for (const arr of [this.charGpuParts, this.enemyGpuParts, this.wepGpuParts]) {
          for (const g of arr) {
            for (const ek of ["texEnt", "normEnt", "metalEnt", "detailAlbEnt", "detailNormEnt"]) {
              if (g[ek] && g[ek].key) activeKeys.add(g[ek].key);
            }
          }
        }
        for (const [k, ent] of this._texPool.entries()) {
          if (!activeKeys.has(k)) {
            ent.disposed = true;
            if (ent.tex) this.gl.deleteTexture(ent.tex);
            this._texPool.delete(k);
          }
        }
      }
      this._hitScanCache = null;
      this._da3dCache = null;
      this._bulletSimCache = null;
      this.render();
    }

    getCurrentClip() {
      return this.clip;
    }

    getCurrentYawRad() {
      return this._getPlayerYawRad(this.t60);
    }

    _getHitWindows(mv) {
      if (!mv) return [[0, 0]];
      if (Array.isArray(mv.hitWins) && mv.hitWins.length) {
        return mv.hitWins;
      }
      const hs = mv.hitStart ?? mv.startupF ?? 0;
      const he = mv.hitEnd ?? (hs + Math.max(0, (mv.activeF || 1) - 1));
      return [[hs, he]];
    }

    resetEnemyReaction(preserveTriggeredKey = false) {
      const er = this._enemyReact;
      er.active = false;
      er.clip = null;
      er.curF = 0;
      er.fromClip = null;
      er.fromF = 0;
      er.blendF = 0;
      er.kbCur = 0;
      er.kbStart = 0;
      er.kbTarget = 0;
      er.kbT = 0;
      er.hitFlashF = 0;
      er.impactPt = null;
      if (!preserveTriggeredKey) {
        er.triggeredKey = "";
        if (er.triggeredKeys) er.triggeredKeys.clear();
      }
      er.returningToIdle = false;
    }

    setAnimationClip(animRes, blendOpts) {
      if (!animRes || !animRes.ok || !this.skeleton) {
        this.clip = null;
        this._blendState = null;
        this._da3dCache = null;
        this.resetEnemyReaction();
        return;
      }
      if (blendOpts && blendOpts.keepEnemyReact) {
        this._enemyReact.triggeredKey = "";
        if (this._enemyReact.triggeredKeys) this._enemyReact.triggeredKeys.clear();
      } else {
        this.resetEnemyReaction();
      }
      if (blendOpts && blendOpts.fromClip && blendOpts.blendFrames > 0) {
        this._blendState = {
          fromClip: blendOpts.fromClip,
          fromF: Number(blendOpts.fromF) || 0,
          durF: Number(blendOpts.blendFrames) || 10,
          fromYawRad: typeof blendOpts.fromYawRad === "number" ? blendOpts.fromYawRad : 0,
        };
      } else {
        this._blendState = null;
      }
      const raw = b64ToBytes(animRes.dataB64);
      const isI16 = animRes.quatFmt ? (animRes.quatFmt === "i16") : (this.skeleton.quatFmt === "i16");
      this.clip = this._buildClipObj(animRes.hkx, animRes.frameCount, animRes.fps || 30, animRes.total60Frames || 1, raw, isI16);
      this._da3dCache = null;
      this._hitScanCache = null;
      this._bulletSimCache = null;
      this.evaluatePose(this.t60);
    }

    _advanceEnemyReaction(dt60, moveKey, prevF) {
      if (!this.opts.showEnemy || !this.moveMeta) return;
      const er = this._enemyReact;
      const stepF = Math.max(0, Number(dt60) || 0);
      if (stepF > 0 && er.active) {
        er.curF += stepF;
        er.blendF += stepF;
        er.kbT = Math.min(er.kbDur, er.kbT + stepF);
        er.hitFlashF = Math.max(0, er.hitFlashF - stepF);
        const uKb = er.kbDur > 0 ? Math.min(1.0, er.kbT / er.kbDur) : 1.0;
        const easeKb = 1.0 - Math.pow(1.0 - uKb, 3.0);
        er.kbCur = er.kbStart + (er.kbTarget - er.kbStart) * easeKb;
        if (!er.returningToIdle && er.clip && er.curF >= Math.max(12, (er.clip.total60 || 60) - 2)) {
          if (this.idleClip) {
            er.returningToIdle = true;
            er.fromClip = er.clip;
            er.fromF = er.curF;
            er.clip = this.idleClip;
            er.curF = 0;
            er.blendF = 0;
            er.blendDur = 10.0;
            er.kbStart = er.kbCur;
            er.kbTarget = 0;
            er.kbT = 0;
            er.kbDur = 14.0;
          } else {
            this.resetEnemyReaction(true);
          }
        } else if (er.returningToIdle && er.blendF >= er.blendDur && er.kbT >= er.kbDur) {
          this.resetEnemyReaction(true);
        }
      }
      const hitScan = this._scanFirst3dHit();
      const key = String(moveKey || (this.moveMeta ? this.moveMeta.aid : ""));
      const hitEvents = hitScan.hitEvents || (hitScan.firstHitF !== null ? [{ f: hitScan.firstHitF, wi: 0, impactPt: hitScan.impactPt }] : []);
      for (const he of hitEvents) {
        const hKey = `${key}|w${he.wi}`;
        const crossedHit = (typeof prevF === "number" && Number.isFinite(prevF))
          ? (prevF < he.f && this.t60 >= he.f)
          : (this.t60 >= he.f && this.t60 <= he.f + Math.max(3, stepF + 1));
        if (crossedHit && !er.triggeredKeys.has(hKey)) {
          er.triggeredKeys.add(hKey);
          er.triggeredKey = key;
          const dl = he.dmgLv !== undefined ? he.dmgLv : (this.moveMeta.dmgLv !== undefined ? this.moveMeta.dmgLv : 1);
          const dlKey = String(dl);
          const rHkx = this.reactionMap[dlKey] || this.reactionMap["1"];
          const rClip = rHkx ? this.reactionClips[rHkx] : null;
          const prevClip = er.active ? er.clip : this.idleClip;
          const prevFClip = er.active ? er.curF : 0;
          er.active = true;
          er.returningToIdle = false;
          er.fromClip = prevClip || null;
          er.fromF = prevFClip;
          er.clip = rClip || this.idleClip || null;
          er.curF = 0;
          er.blendF = 0;
          er.blendDur = prevClip ? 6.0 : 0;
          er.dmgLv = dl;
          er.hitFlashF = 7.0;
          er.impactPt = he.impactPt || hitScan.impactPt || null;
          const baseKb = he.kb !== undefined ? he.kb : (this.moveMeta.kb || 0.25);
          const stepKb = Math.min(0.45, Math.max(0.08, baseKb * 0.20 + (dl >= 3 ? 0.12 : 0.0)));
          er.kbStart = er.kbCur;
          er.kbTarget = Math.min(0.62, er.kbCur * 0.55 + stepKb);
          er.kbT = 0;
          er.kbDur = 14.0;
        }
      }
    }

    setPlaybackContext(t60, moveMeta, evalRes, opts) {
      this.moveMeta = moveMeta || null;
      this.evalRes = evalRes || null;
      if (opts) {
        const next = Object.assign({}, this.opts, opts);
        if (opts.turnMode !== undefined) {
          next.turnMode = opts.turnMode === "preturn" ? "preturn" : (opts.turnMode === "turn" ? "turn" : "straight");
          next.previewTurn = next.turnMode !== "straight";
        } else if (opts.previewTurn !== undefined) {
          next.turnMode = opts.previewTurn ? "turn" : "straight";
        }
        this.opts = next;
      }
      this.evaluatePose(t60);
      if (opts && opts.scrub) {
        this.resetEnemyReaction();
      } else if (opts && opts.playing) {
        this._advanceEnemyReaction(opts.dt60 || 0, opts.moveKey, opts.prevF);
      }
      this.render();
    }

    _evaluateClipInto(clip, t60, outSkinMats, outWorldOpt) {
      if (!this.skeleton) return;
      const sk = this.skeleton;
      const n = sk.bones.length;
      if (!clip || clip.frameCount <= 0) {
        for (let i = 0; i < n; i++) {
          if (outWorldOpt && outWorldOpt[i]) outWorldOpt[i].set(this.refWorld[i]);
          if (outSkinMats) outSkinMats.set(m4Identity(), i * 16);
        }
        return;
      }
      const samplePos = Math.max(0, Math.min(clip.frameCount - 1, (t60 * clip.fps) / 60.0));
      const fA = Math.floor(samplePos);
      const fB = Math.min(clip.frameCount - 1, fA + 1);
      const alpha = samplePos - fA;

      const offA = fA * clip.stride;
      const offB = fB * clip.stride;
      const qBytes = clip.qBytes || (clip.isI16 ? 8 : 4);
      const tMap = {};
      for (let ti = 0; ti < clip.nt; ti++) {
        const bi = sk.transBoneIndices[ti];
        const tOffA = offA + n * qBytes + ti * 6;
        const tOffB = offB + n * qBytes + ti * 6;
        const ax = clip.dv.getInt16(tOffA, true) / 2000.0, ay = clip.dv.getInt16(tOffA + 2, true) / 2000.0, az = clip.dv.getInt16(tOffA + 4, true) / 2000.0;
        const bx = clip.dv.getInt16(tOffB, true) / 2000.0, by = clip.dv.getInt16(tOffB + 2, true) / 2000.0, bz = clip.dv.getInt16(tOffB + 4, true) / 2000.0;
        tMap[bi] = [ax + (bx - ax) * alpha, ay + (by - ay) * alpha, az + (bz - az) * alpha];
      }

      const loc = new Float32Array(16);
      const skM = new Float32Array(16);
      const worlds = outWorldOpt || this._evalTmpWorld;
      for (let i = 0; i < n; i++) {
        let ax, ay, az, aw, bx, by, bz, bw;
        if (clip.isI16) {
          const qa = offA + i * 8, qb = offB + i * 8;
          ax = clip.dv.getInt16(qa, true) / 32767.0; ay = clip.dv.getInt16(qa + 2, true) / 32767.0; az = clip.dv.getInt16(qa + 4, true) / 32767.0; aw = clip.dv.getInt16(qa + 6, true) / 32767.0;
          bx = clip.dv.getInt16(qb, true) / 32767.0; by = clip.dv.getInt16(qb + 2, true) / 32767.0; bz = clip.dv.getInt16(qb + 4, true) / 32767.0; bw = clip.dv.getInt16(qb + 6, true) / 32767.0;
        } else {
          const qa = offA + i * 4, qb = offB + i * 4;
          ax = clip.i8[qa] / 127; ay = clip.i8[qa + 1] / 127; az = clip.i8[qa + 2] / 127; aw = clip.i8[qa + 3] / 127;
          bx = clip.i8[qb] / 127; by = clip.i8[qb + 1] / 127; bz = clip.i8[qb + 2] / 127; bw = clip.i8[qb + 3] / 127;
        }
        const dot = ax * bx + ay * by + az * bz + aw * bw;
        if (dot < 0) { bx = -bx; by = -by; bz = -bz; bw = -bw; }
        let qx = ax + (bx - ax) * alpha;
        let qy = ay + (by - ay) * alpha;
        let qz = az + (bz - az) * alpha;
        let qw = aw + (bw - aw) * alpha;
        const ql = Math.hypot(qx, qy, qz, qw) || 1;
        qx /= ql; qy /= ql; qz /= ql; qw /= ql;
        const tr = tMap[i] || sk.refTrans[i];
        m4FromQuatTrans(qx, qy, qz, qw, tr[0], tr[1], tr[2], loc);
        const p = sk.parents[i];
        if (p >= 0) m4Mul(worlds[p], loc, worlds[i]);
        else worlds[i].set(loc);
        if (outSkinMats) {
          m4Mul(worlds[i], this.refInv[i], skM);
          outSkinMats.set(skM, i * 16);
        }
      }
    }

    _sampleClipLocal(clip, t60) {
      const sk = this.skeleton;
      const n = sk.bones.length;
      const samplePos = Math.max(0, Math.min(clip.frameCount - 1, (t60 * clip.fps) / 60.0));
      const fA = Math.floor(samplePos);
      const fB = Math.min(clip.frameCount - 1, fA + 1);
      const alpha = samplePos - fA;
      const offA = fA * clip.stride;
      const offB = fB * clip.stride;
      const qBytes = clip.qBytes || (clip.isI16 ? 8 : 4);
      const tMap = {};
      for (let ti = 0; ti < clip.nt; ti++) {
        const bi = sk.transBoneIndices[ti];
        const tOffA = offA + n * qBytes + ti * 6;
        const tOffB = offB + n * qBytes + ti * 6;
        const ax = clip.dv.getInt16(tOffA, true) / 2000.0, ay = clip.dv.getInt16(tOffA + 2, true) / 2000.0, az = clip.dv.getInt16(tOffA + 4, true) / 2000.0;
        const bx = clip.dv.getInt16(tOffB, true) / 2000.0, by = clip.dv.getInt16(tOffB + 2, true) / 2000.0, bz = clip.dv.getInt16(tOffB + 4, true) / 2000.0;
        tMap[bi] = [ax + (bx - ax) * alpha, ay + (by - ay) * alpha, az + (bz - az) * alpha];
      }
      const quats = new Float32Array(n * 4);
      for (let i = 0; i < n; i++) {
        let ax, ay, az, aw, bx, by, bz, bw;
        if (clip.isI16) {
          const qa = offA + i * 8, qb = offB + i * 8;
          ax = clip.dv.getInt16(qa, true) / 32767.0; ay = clip.dv.getInt16(qa + 2, true) / 32767.0; az = clip.dv.getInt16(qa + 4, true) / 32767.0; aw = clip.dv.getInt16(qa + 6, true) / 32767.0;
          bx = clip.dv.getInt16(qb, true) / 32767.0; by = clip.dv.getInt16(qb + 2, true) / 32767.0; bz = clip.dv.getInt16(qb + 4, true) / 32767.0; bw = clip.dv.getInt16(qb + 6, true) / 32767.0;
        } else {
          const qa = offA + i * 4, qb = offB + i * 4;
          ax = clip.i8[qa] / 127; ay = clip.i8[qa + 1] / 127; az = clip.i8[qa + 2] / 127; aw = clip.i8[qa + 3] / 127;
          bx = clip.i8[qb] / 127; by = clip.i8[qb + 1] / 127; bz = clip.i8[qb + 2] / 127; bw = clip.i8[qb + 3] / 127;
        }
        if (ax * bx + ay * by + az * bz + aw * bw < 0) { bx = -bx; by = -by; bz = -bz; bw = -bw; }
        let qx = ax + (bx - ax) * alpha;
        let qy = ay + (by - ay) * alpha;
        let qz = az + (bz - az) * alpha;
        let qw = aw + (bw - aw) * alpha;
        const ql = Math.hypot(qx, qy, qz, qw) || 1;
        quats[i * 4] = qx / ql;
        quats[i * 4 + 1] = qy / ql;
        quats[i * 4 + 2] = qz / ql;
        quats[i * 4 + 3] = qw / ql;
      }
      return { quats, tMap };
    }

    _evaluateBlendedInto(fromClip, fromF, toClip, toF, w, outSkinMats, outWorldOpt) {
      if (!this.skeleton || !fromClip || !toClip) {
        this._evaluateClipInto(toClip, toF, outSkinMats, outWorldOpt);
        return;
      }
      const sk = this.skeleton;
      const n = sk.bones.length;
      const u = w * w * (3 - 2 * w); // smoothstep crossfade
      const sA = this._sampleClipLocal(fromClip, fromF);
      const sB = this._sampleClipLocal(toClip, toF);
      const loc = new Float32Array(16);
      const skM = new Float32Array(16);
      const worlds = outWorldOpt || this._evalTmpWorld;
      for (let i = 0; i < n; i++) {
        const ax = sA.quats[i * 4], ay = sA.quats[i * 4 + 1], az = sA.quats[i * 4 + 2], aw = sA.quats[i * 4 + 3];
        let bx = sB.quats[i * 4], by = sB.quats[i * 4 + 1], bz = sB.quats[i * 4 + 2], bw = sB.quats[i * 4 + 3];
        if (ax * bx + ay * by + az * bz + aw * bw < 0) { bx = -bx; by = -by; bz = -bz; bw = -bw; }
        let qx = ax + (bx - ax) * u;
        let qy = ay + (by - ay) * u;
        let qz = az + (bz - az) * u;
        let qw = aw + (bw - aw) * u;
        const ql = Math.hypot(qx, qy, qz, qw) || 1;
        qx /= ql; qy /= ql; qz /= ql; qw /= ql;
        const trA = sA.tMap[i] || sk.refTrans[i];
        const trB = sB.tMap[i] || sk.refTrans[i];
        const tx = trA[0] + (trB[0] - trA[0]) * u;
        const ty = trA[1] + (trB[1] - trA[1]) * u;
        const tz = trA[2] + (trB[2] - trA[2]) * u;
        m4FromQuatTrans(qx, qy, qz, qw, tx, ty, tz, loc);
        const p = sk.parents[i];
        if (p >= 0) m4Mul(worlds[p], loc, worlds[i]);
        else worlds[i].set(loc);
        if (outSkinMats) {
          m4Mul(worlds[i], this.refInv[i], skM);
          outSkinMats.set(skM, i * 16);
        }
      }
    }

    evaluatePose(t60) {
      this.t60 = t60 || 0;
      if (this._blendState && this.clip && this.t60 >= 0 && this.t60 < this._blendState.durF) {
        const bs = this._blendState;
        const w = Math.max(0, Math.min(1, this.t60 / bs.durF));
        const maxOut = Math.max(0, (bs.fromClip.total60 || 1) - 1);
        const outF = Math.min(maxOut, bs.fromF + this.t60);
        this._evaluateBlendedInto(bs.fromClip, outF, this.clip, this.t60, w, this.skinMats, this.animWorld);
      } else {
        if (this._blendState && this.t60 >= this._blendState.durF) this._blendState = null;
        this._evaluateClipInto(this.clip, this.t60, this.skinMats, this.animWorld);
      }
    }

    _evalStartupYawAt(f60, targetRad, mv) {
      if (!mv || !targetRad) return 0;
      const hitStart = mv.hitStart ?? mv.startupF ?? 0;
      const rawLock = Number(mv.turnLockF || 0);
      const turnEndF = (rawLock > 0 && hitStart > 0)
        ? Math.min(rawLock, hitStart)
        : (hitStart > 0 ? Math.max(0, hitStart - 2) : 0);
      if (turnEndF <= 0) return targetRad;
      const deg = Math.abs((targetRad * 180) / Math.PI);
      const turnDur = Math.max(4, Math.min(turnEndF, Math.ceil(deg / 7.5)));
      const turnStartF = Math.max(0, turnEndF - turnDur);
      if (turnEndF <= 1 || turnDur <= 1) return targetRad;
      if (f60 <= turnStartF) return 0;
      if (f60 >= turnEndF) return targetRad;
      const u = (f60 - turnStartF) / turnDur;
      return targetRad * (u * u * (3 - 2 * u));
    }

    _compute3dDeadAngle() {
      const mv = this.moveMeta;
      const ev = this.evalRes;
      const wins = this._getHitWindows(mv);
      if (!this.skeleton || !this.clip || !mv || !ev || !this.animWorld.length || mv.bulletOnly || !wins.length) {
        return {
          rawSegs: [],
          rawFrames: [],
          straightHitF: null,
          bestHitF: null,
          bestIdx: 0,
          bestTheta: 0,
          framesSaved: 0,
          missRecovery: false,
          turnDir: "Straight",
          turnDeg: 0,
          ghostSegs: [],
        };
      }
      const dTarget = ev.dTarget || 1.0;
      const [locBase, locTip] = this._getWeaponSegmentLocal();
      const hitR = mv.hitR || 0.34;
      const bsFlag = this.wepGpuPart?.bodySkinned ? 1 : 0;
      const pairedFlag = this._shouldShowLeftWeapon() ? 1 : 0;
      const mode = this.opts.turnMode || (this.opts.previewTurn ? "turn" : "straight");
      const rule = this.opts.turnRule || "faster";
      const winKey = wins.map((w) => `${w[0]}-${w[1]}`).join(",");
      const key = `${this.clip.hkx}|${mv.aid}|${winKey}|${dTarget.toFixed(3)}|${locBase[0].toFixed(3)},${locBase[1].toFixed(3)},${locBase[2].toFixed(3)}|${locTip[0].toFixed(3)},${locTip[1].toFixed(3)},${locTip[2].toFixed(3)}|${hitR.toFixed(3)}|${bsFlag}|${pairedFlag}|${mode}|${rule}`;
      if (this._da3dCache && this._da3dCache.key === key) {
        return this._da3dCache.res;
      }
      const thresh = hitR + ENEMY_HURT_R;
      const solidMargin = Math.min(0.10, hitR * 0.25);
      const rawSegs = [];
      const rawFrames = [];
      for (let wi = 0; wi < wins.length; wi++) {
        const wStart = wins[wi][0];
        const wEnd = wins[wi][1];
        for (let f = wStart; f <= wEnd; f++) {
          this._evaluateClipInto(this.clip, f, null, this._scanTmpWorld);
          const atts = this._getWeaponAttachMatrices(null, this._scanTmpWorld);
          const segs = [];
          for (const att of atts) {
            segs.push({
              isLeft: att.isLeft,
              pA: transformPt(att.glMat, locBase),
              pB: transformPt(att.glMat, locTip),
            });
          }
          rawSegs.push(segs);
          rawFrames.push({ f, wi });
        }
      }
      const useStartupCurve = mode === "turn";
      const earliestAtYaw = (rad, withCurve) => {
        const constRot = (!withCurve && rad !== 0) ? m4RotateY(rad) : null;
        for (let i = 0; i < rawSegs.length; i++) {
          const segs = rawSegs[i];
          const ff = rawFrames[i] ? rawFrames[i].f : i;
          const rot = withCurve
            ? (() => { const yr = this._evalStartupYawAt(ff, rad, mv); return yr !== 0 ? m4RotateY(yr) : null; })()
            : constRot;
          let minDist = 1e9;
          let hit = false;
          for (const s of segs) {
            const pA = rot ? transformPt(rot, s.pA) : s.pA;
            const pB = rot ? transformPt(rot, s.pB) : s.pB;
            const d = distSegCylinderY(pA, pB, 0, -dTarget, 0.0, 1.75);
            if (d < minDist) minDist = d;
            if (d <= thresh) hit = true;
          }
          if (hit) return { idx: i, f: ff, minDist };
        }
        return null;
      };

      const straight = earliestAtYaw(0, false);
      let best = straight;
      let bestTh = 0;
      for (let th = -120; th <= 120; th += 2) {
        const cur = th === 0 ? straight : earliestAtYaw((th * Math.PI) / 180, useStartupCurve);
        if (!cur) continue;
        let better = false;
        if (!best || cur.f < best.f) {
          better = true;
        } else if (cur.f === best.f) {
          const curSolid = cur.minDist <= thresh - solidMargin;
          const bestSolid = best.minDist <= thresh - solidMargin;
          if (curSolid && !bestSolid) {
            better = true;
          } else if (curSolid && bestSolid) {
            better = Math.abs(th) < Math.abs(bestTh) || (Math.abs(th) === Math.abs(bestTh) && cur.minDist < best.minDist);
          } else if (!curSolid && !bestSolid) {
            better = cur.minDist < best.minDist - 1e-4 || (Math.abs(cur.minDist - best.minDist) <= 1e-4 && Math.abs(th) < Math.abs(bestTh));
          }
        }
        if (better) {
          best = cur;
          bestTh = th;
        }
      }

      const missRecoveryAvailable = Boolean(!straight && best && Math.abs(bestTh) >= 6);
      const missRecoveryF = missRecoveryAvailable ? best.f : null;
      const missRecoveryDeg = missRecoveryAvailable ? Math.abs(bestTh) : 0;
      const missRecoveryDir = missRecoveryAvailable ? (bestTh > 0 ? "Left" : "Right") : "Straight";
      let framesSaved = 0;
      let missRecovery = false;
      let bestTheta = 0;
      let bestIdx = straight ? straight.idx : 0;
      let bestHitF = straight ? straight.f : null;
      let turnDir = "Straight";
      let turnDeg = 0;
      if (straight && best && best.f < straight.f && Math.abs(bestTh) >= 6) {
        framesSaved = straight.f - best.f;
        bestTheta = bestTh;
        bestIdx = best.idx;
        bestHitF = best.f;
        turnDir = bestTh > 0 ? "Left" : "Right";
        turnDeg = Math.abs(bestTh);
      } else if (missRecoveryAvailable && rule === "connect") {
        framesSaved = 0;
        missRecovery = true;
        bestTheta = bestTh;
        bestIdx = best.idx;
        bestHitF = best.f;
        turnDir = bestTh > 0 ? "Left" : "Right";
        turnDeg = Math.abs(bestTh);
      }

      const ghostSegs = [];
      if ((framesSaved > 0 || missRecovery) && rawSegs[bestIdx]) {
        const gTargetRad = (bestTheta * Math.PI) / 180;
        const gYaw = useStartupCurve ? this._evalStartupYawAt(bestHitF, gTargetRad, mv) : gTargetRad;
        const gRot = gYaw !== 0 ? m4RotateY(gYaw) : null;
        for (const s of rawSegs[bestIdx]) {
          ghostSegs.push({
            isLeft: s.isLeft,
            pA: gRot ? transformPt(gRot, s.pA) : s.pA,
            pB: gRot ? transformPt(gRot, s.pB) : s.pB,
          });
        }
      }
      const res = {
        rawSegs,
        rawFrames,
        straightHitF: straight ? straight.f : null,
        bestHitF,
        bestIdx,
        bestTheta,
        framesSaved,
        missRecovery,
        missRecoveryAvailable,
        missRecoveryF,
        missRecoveryDeg,
        missRecoveryDir,
        turnDir,
        turnDeg,
        ghostSegs,
      };
      this._da3dCache = { key, res };
      return res;
    }

    getDeadAngle3d() {
      return this._compute3dDeadAngle();
    }

    _getTurnWindow(da3d) {
      const mv = this.moveMeta;
      if (!mv) return { turnStartF: 0, turnEndF: 0, turnDur: 0 };
      const targetDeg = (da3d && (da3d.framesSaved > 0 || da3d.missRecovery)) ? da3d.bestTheta : 0;
      const deg = Math.abs(targetDeg);
      const hitStart = mv.hitStart ?? mv.startupF ?? 0;
      const rawLock = Number(mv.turnLockF || 0);
      const turnEndF = (rawLock > 0 && hitStart > 0)
        ? Math.min(rawLock, hitStart)
        : (hitStart > 0 ? Math.max(0, hitStart - 2) : 0);
      if (turnEndF <= 0 || deg <= 0) return { turnStartF: 0, turnEndF, turnDur: 0 };
      const turnDur = Math.max(4, Math.min(turnEndF, Math.ceil(deg / 7.5)));
      const turnStartF = Math.max(0, turnEndF - turnDur);
      return { turnStartF, turnEndF, turnDur };
    }

    _getPlayerYawRad(t60) {
      const mode = this.opts.turnMode || (this.opts.previewTurn ? "turn" : "straight");
      let rawYaw = 0;
      if (mode !== "straight" && this.moveMeta) {
        const da3d = this._compute3dDeadAngle();
        const targetDeg = (da3d && (da3d.framesSaved > 0 || da3d.missRecovery)) ? da3d.bestTheta : 0;
        if (targetDeg) {
          const targetRad = (targetDeg * Math.PI) / 180;
          if (mode === "preturn") {
            rawYaw = targetRad;
          } else {
            rawYaw = this._evalStartupYawAt(t60, targetRad, this.moveMeta);
          }
        }
      }
      if (this._blendState && t60 >= 0 && t60 < this._blendState.durF && typeof this._blendState.fromYawRad === "number") {
        const w = Math.max(0, Math.min(1, t60 / this._blendState.durF));
        const s = w * w * (3 - 2 * w);
        return this._blendState.fromYawRad + (rawYaw - this._blendState.fromYawRad) * s;
      }
      return rawYaw;
    }

    _getWeaponSegmentLocal() {
      const dm = this.wepDummies;
      if (this.wepGpuPart?.bodySkinned) {
        return [[0, -0.02, 0], [0, -0.35, 0]];
      }
      if (dm && Array.isArray(dm["100"]) && Math.hypot(dm["100"][0], dm["100"][1], dm["100"][2]) > 0.12) {
        const pTip = [dm["100"][0], dm["100"][1], dm["100"][2]];
        const tipMag = Math.hypot(pTip[0], pTip[1], pTip[2]);
        const pBase = (Array.isArray(dm["110"]) && Math.hypot(dm["110"][0], dm["110"][1], dm["110"][2]) < tipMag)
          ? [dm["110"][0], dm["110"][1], dm["110"][2]]
          : [0, 0, 0];
        return [pBase, pTip];
      }
      const yBase = -(this.evalRes?.baseOff || this.moveMeta?.refBase || 0.22);
      const yTip = -(this.evalRes?.weaponLen || this.moveMeta?.refLen || 1.25);
      return [[0, yBase, 0], [0, yTip, 0]];
    }

    _shouldShowLeftWeapon() {
      const mv = this.moveMeta;
      if (!mv) return false;
      const isDual = mv.grip === "Dual" || (mv.aid >= 34000 && mv.aid < 35000);
      if (isDual) return true;
      if (!this.opts.pairedWeapon) return false;
      if (this.opts.isAowMode) {
        return (this.opts.aowGrip || "2H") === "2H";
      }
      return mv.grip === "2H";
    }

    _getWeaponAttachMatrices(playerRot = null, worldArr = null) {
      const worlds = worldArr || this.animWorld;
      const showLeft = this._shouldShowLeftWeapon();
      const rw = this.boneMap["R_Weapon"];
      const lw = this.boneMap["L_Weapon"];
      const out = [];
      if (rw !== undefined && worlds[rw]) {
        const w = m4Mul(worlds[rw], M_ATTACH_R);
        let gm = m4Mul(M_ER_TO_GL, w);
        if (playerRot) gm = m4Mul(playerRot, gm);
        out.push({ isLeft: false, glMat: gm });
      }
      if (lw !== undefined && worlds[lw] && showLeft) {
        const w = m4Mul(worlds[lw], M_ATTACH_L);
        let gm = m4Mul(M_ER_TO_GL, w);
        if (playerRot) gm = m4Mul(playerRot, gm);
        out.push({ isLeft: true, glMat: gm });
      }
      return out;
    }

    _pushSphereWireframe(verts, c, r) {
      const seg = 14;
      const cx = c[0], cy = c[1], cz = c[2];
      for (let i = 0; i < seg; i++) {
        const a0 = (i / seg) * Math.PI * 2, a1 = ((i + 1) / seg) * Math.PI * 2;
        const c0 = Math.cos(a0) * r, s0 = Math.sin(a0) * r;
        const c1 = Math.cos(a1) * r, s1 = Math.sin(a1) * r;
        verts.push(cx + c0, cy, cz + s0, cx + c1, cy, cz + s1);
        verts.push(cx + c0, cy + s0, cz, cx + c1, cy + s1, cz);
        verts.push(cx, cy + c0, cz + s0, cx, cy + c1, cz + s1);
      }
    }

    _vfxHash(seed) {
      let x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
      return x - Math.floor(x);
    }

    _inferMoveElementRgb() {
      const mv = this.moveMeta;
      const b0 = mv && Array.isArray(mv.bullets) && mv.bullets.length ? mv.bullets[0] : null;
      if (b0 && b0.elem && ELEM_RGB[b0.elem]) {
        const c = ELEM_RGB[b0.elem];
        return [c[0], c[1], c[2]];
      }
      const txt = `${mv?.label || ""} ${mv?.hkx || ""}`.toLowerCase();
      if (/frost|ice|cold|moon|glint|wolf|carian|ranni|star/.test(txt)) return [0.58, 0.82, 1.0];
      if (/blood|corpse|mohg|hem|bleed/.test(txt)) return [0.92, 0.24, 0.26];
      if (/flame|fire|messmer|lava|magma|burn/.test(txt)) return [1.0, 0.42, 0.16];
      if (/light|thunder|storm|wind/.test(txt)) return [0.88, 0.90, 0.72];
      if (/holy|sacred|gold|consort|crux|order/.test(txt)) return [1.0, 0.86, 0.48];
      return [0.68, 0.82, 1.0];
    }

    _resolveBulletVfx(b, isHit = false) {
      const sid = isHit ? (b.sfxH || b.sfxB) : (b.sfxB || b.sfxH);
      const vm = sid ? (this.vfxMeta && this.vfxMeta[String(sid)]) : null;
      const fallback = (b.elem && b.elem !== "phys" && ELEM_RGB[b.elem]) ? ELEM_RGB[b.elem] : this._inferMoveElementRgb();
      let rgb = fallback;
      let rgb2 = fallback;
      if (vm && Array.isArray(vm.rgb) && vm.rgb.length >= 3) {
        const mx = Math.max(vm.rgb[0], vm.rgb[1], vm.rgb[2]);
        const mn = Math.min(vm.rgb[0], vm.rgb[1], vm.rgb[2]);
        if (mx - mn >= 0.08 && mx > 0.22) {
          rgb = [vm.rgb[0], vm.rgb[1], vm.rgb[2]];
        }
      }
      if (vm && Array.isArray(vm.rgb2) && vm.rgb2.length >= 3) {
        const mx2 = Math.max(vm.rgb2[0], vm.rgb2[1], vm.rgb2[2]);
        const mn2 = Math.min(vm.rgb2[0], vm.rgb2[1], vm.rgb2[2]);
        if (mx2 - mn2 >= 0.08 && mx2 > 0.22) {
          rgb2 = [vm.rgb2[0], vm.rgb2[1], vm.rgb2[2]];
        } else {
          rgb2 = rgb;
        }
      } else {
        rgb2 = rgb;
      }
      const layers = (vm && Array.isArray(vm.layers) && vm.layers.length) ? vm.layers : null;
      const grid = (vm && Array.isArray(vm.grid) && vm.grid.length >= 3)
        ? vm.grid
        : (layers && layers[0] ? [layers[0][1] || 1, layers[0][2] || 1, layers[0][3] || 1] : [1, 1, 1]);
      const isAdditive = (layers && layers[0] && layers[0][4] !== undefined) ? Boolean(layers[0][4]) : true;
      return {
        rgb,
        rgb2,
        meshStem: (vm && vm.mesh) ? vm.mesh : "",
        texStem: (vm && vm.tex) ? vm.tex : "",
        grid,
        layers,
        isAdditive,
      };
    }

    _getBulletOriginAt(dmy, spawnF, groundFlag) {
      const yaw = this._getPlayerYawRad(spawnF);
      const pRot = yaw !== 0 ? m4RotateY(yaw) : null;
      let pos = null;
      if (this.skeleton && this.clip && this._scanTmpWorld.length) {
        this._evaluateClipInto(this.clip, spawnF, null, this._scanTmpWorld);
        const rawDmy = Number(dmy) || 100;
        const subDmy = rawDmy >= 10000 ? (rawDmy % 1000) : rawDmy;
        const isLeftWep = (rawDmy >= 11000 && rawDmy < 12000) || (rawDmy >= 20000 && rawDmy < 21000);
        if (rawDmy >= 10000 || (rawDmy >= 101 && rawDmy <= 125)) {
          const wb = this.boneMap[isLeftWep ? "L_Weapon" : "R_Weapon"];
          if (wb !== undefined && this._scanTmpWorld[wb]) {
            const w = m4Mul(this._scanTmpWorld[wb], isLeftWep ? M_ATTACH_L : M_ATTACH_R);
            let gm = m4Mul(M_ER_TO_GL, w);
            if (pRot) gm = m4Mul(pRot, gm);
            const loc = (!isLeftWep && this.wepDummies && Array.isArray(this.wepDummies[String(subDmy)]))
              ? this.wepDummies[String(subDmy)]
              : (!isLeftWep && this.wepDummies && Array.isArray(this.wepDummies["100"]) ? this.wepDummies["100"] : (isLeftWep ? [0, -0.65, 0] : [0, -0.75, 0]));
            pos = transformPt(gm, loc);
          }
        } else if (rawDmy === 220 || rawDmy === 91) {
          const headB = this.boneMap["Head"];
          const spB = this.boneMap["Spine2"] ?? this.boneMap["Pelvis"];
          const useB = headB !== undefined ? headB : spB;
          const off = headB !== undefined ? [0, 0.08, -0.18] : [0, 0.32, -0.15];
          if (useB !== undefined && this._scanTmpWorld[useB]) {
            let gm = m4Mul(M_ER_TO_GL, this._scanTmpWorld[useB]);
            if (pRot) gm = m4Mul(pRot, gm);
            pos = transformPt(gm, off);
          }
        } else if (rawDmy === 250 || rawDmy === 280 || rawDmy === 832 || rawDmy === 900) {
          const pelB = this.boneMap["Pelvis"] ?? this.boneMap["Root"];
          if (pelB !== undefined && this._scanTmpWorld[pelB]) {
            let gm = m4Mul(M_ER_TO_GL, this._scanTmpWorld[pelB]);
            if (pRot) gm = m4Mul(pRot, gm);
            const gp = transformPt(gm, [0, 0, -0.15]);
            pos = [gp[0], 0.08, gp[2]];
          }
        } else if (subDmy >= 200 && subDmy <= 225) {
          const lw = this.boneMap["L_Weapon"];
          if (lw !== undefined && this._scanTmpWorld[lw]) {
            const w = m4Mul(this._scanTmpWorld[lw], M_ATTACH_L);
            let gm = m4Mul(M_ER_TO_GL, w);
            if (pRot) gm = m4Mul(pRot, gm);
            pos = transformPt(gm, [0, -0.65, 0]);
          }
        } else {
          const bIdx = this.boneMap["R_Hand"] !== undefined && subDmy >= 30 && subDmy <= 49
            ? this.boneMap["R_Hand"]
            : (this.boneMap["Spine2"] ?? this.boneMap["Pelvis"]);
          if (bIdx !== undefined && this._scanTmpWorld[bIdx]) {
            let gm = m4Mul(M_ER_TO_GL, this._scanTmpWorld[bIdx]);
            if (pRot) gm = m4Mul(pRot, gm);
            pos = transformPt(gm, [0, 0, -0.25]);
          }
        }
      }
      if (!pos) {
        pos = transformPt(pRot || m4Identity(), [0, 1.05, -0.45]);
      }
      if (groundFlag) pos = [pos[0], 0.08, pos[2]];
      else pos[1] = Math.max(0.12, pos[1]);
      return { pos, yaw };
    }

    _collectActiveMoveVfx(t60) {
      const mv = this.moveMeta;
      if (!mv || !Array.isArray(mv.vfx) || !mv.vfx.length) return [];
      const out = [];
      const curYaw = this._getPlayerYawRad(t60);
      const pRot = curYaw !== 0 ? m4RotateY(curYaw) : null;
      let atts = null;
      let segLoc = null;
      const fallbackRgb = this._inferMoveElementRgb();
      const wepBestByHand = new Map();
      for (let i = 0; i < mv.vfx.length; i++) {
        const ent = mv.vfx[i];
        if (!Array.isArray(ent) || ent.length < 3) continue;
        const sf = Number(ent[0] || 0);
        const ef = Number(ent[1] || sf + 4);
        if (t60 < sf || t60 > ef) continue;
        const ffxId = Number(ent[2] || 0);
        const dmy = Number(ent[3] ?? 100);
        const vm = this.vfxMeta ? this.vfxMeta[String(ffxId)] : null;
        if (!vm) continue;
        let rgb = fallbackRgb;
        if (Array.isArray(vm.rgb) && vm.rgb.length >= 3) {
          const mx = Math.max(vm.rgb[0], vm.rgb[1], vm.rgb[2]);
          const mn = Math.min(vm.rgb[0], vm.rgb[1], vm.rgb[2]);
          if (mx - mn >= 0.08 && mx > 0.22) rgb = [vm.rgb[0], vm.rgb[1], vm.rgb[2]];
        }
        let rgb2 = rgb;
        if (Array.isArray(vm.rgb2) && vm.rgb2.length >= 3) {
          const mx2 = Math.max(vm.rgb2[0], vm.rgb2[1], vm.rgb2[2]);
          const mn2 = Math.min(vm.rgb2[0], vm.rgb2[1], vm.rgb2[2]);
          if (mx2 - mn2 >= 0.08 && mx2 > 0.22) rgb2 = [vm.rgb2[0], vm.rgb2[1], vm.rgb2[2]];
        }
        const subDmy = dmy >= 10000 ? (dmy % 1000) : dmy;
        const isWep = dmy >= 10000 || (dmy >= 101 && dmy <= 125);
        const wantsLeft = (dmy >= 11000 && dmy < 12000) || (dmy >= 20000 && dmy < 21000);
        let pos = null;
        let dir = [-Math.sin(curYaw), 0, -Math.cos(curYaw)];
        if (isWep && this.skeleton && this.clip && this.animWorld.length) {
          if (!atts) {
            atts = this._getWeaponAttachMatrices(pRot, this.animWorld);
            segLoc = this._getWeaponSegmentLocal();
          }
          const att = (wantsLeft && atts.find((a) => a.isLeft)) || atts[0];
          if (att && segLoc) {
            const pA = transformPt(att.glMat, segLoc[0]);
            const pB = transformPt(att.glMat, segLoc[1]);
            pos = [(pA[0] + pB[0]) * 0.5, (pA[1] + pB[1]) * 0.5, (pA[2] + pB[2]) * 0.5];
            const dx = pB[0] - pA[0], dy = pB[1] - pA[1], dz = pB[2] - pA[2];
            const dl = Math.hypot(dx, dy, dz);
            if (dl > 1e-3) dir = [dx / dl, dy / dl, dz / dl];
          }
        }
        if (!pos) {
          const og = this._getBulletOriginAt(dmy, t60, false);
          pos = og.pos;
          dir = [-Math.sin(og.yaw), 0, -Math.cos(og.yaw)];
        }
        const layers = Array.isArray(vm.layers) && vm.layers.length ? vm.layers : null;
        const grid = Array.isArray(vm.grid) && vm.grid.length >= 3
          ? vm.grid
          : (layers && layers[0] ? [layers[0][1] || 1, layers[0][2] || 1, layers[0][3] || 1] : [1, 1, 1]);
        const isAdditive = (layers && layers[0] && layers[0][4] !== undefined) ? Boolean(layers[0][4]) : true;
        const item = {
          ffxId,
          isWep,
          wantsLeft,
          pos,
          dir,
          r: isWep ? 0.45 : 0.62,
          ageF: t60 - sf,
          lifeF: Math.max(4, ef - sf),
          pts: [],
          rgb,
          rgb2,
          meshStem: vm.mesh || "",
          texStem: vm.tex || "",
          grid,
          layers,
          isAdditive,
          seed: ffxId * 17 + i * 31,
          hasVfx: true,
        };
        if (isWep) {
          const handK = wantsLeft ? 1 : 0;
          const prev = wepBestByHand.get(handK);
          const score = (item.meshStem ? 10 : 0) + (grid[2] > 1 ? 4 : 0) + (Array.isArray(vm.rgb) ? 2 : 0);
          if (!prev || score > prev.score) {
            wepBestByHand.set(handK, { score, item });
          }
        } else {
          out.push(item);
        }
      }
      for (const entry of wepBestByHand.values()) {
        out.push(entry.item);
      }
      return out;
    }

    _simulateBulletsAt(targetT60) {
      const mv = this.moveMeta;
      const ev = this.evalRes;
      if (!mv || !Array.isArray(mv.bullets) || !mv.bullets.length || !ev) {
        return { active: [], trails: [], hitEvents: [], impactBursts: [] };
      }
      const dTarget = ev.dTarget || 1.0;
      const mode = this.opts.turnMode || (this.opts.previewTurn ? "turn" : "straight");
      const da3d = this._compute3dDeadAngle();
      const targetDeg = (da3d && (da3d.framesSaved > 0 || da3d.missRecovery)) ? da3d.bestTheta : 0;
      const tEnd = Math.max(0, Number(targetT60) || 0);
      const tQ = Math.round(tEnd * 4);
      const cKey = `${this.clip?.hkx || ""}|${mv.aid}|${dTarget.toFixed(3)}|${mode}|${targetDeg}|${tQ}`;
      if (this._bulletSimCache && this._bulletSimCache.key === cKey) {
        return this._bulletSimCache.res;
      }

      const insts = [];
      const expandBullet = (bSpec, originPos, baseYawRad, spawnF, hitKeyPrefix) => {
        const count = Math.max(1, bSpec.num || 1);
        const iv = bSpec.intervalF || 0;
        const baseYRad = (-(bSpec.angY || 0) * Math.PI) / 180;
        const stepYRad = (-(bSpec.angSpreadY || 0) * Math.PI) / 180;
        const baseXRad = (-(bSpec.angX || 0) * Math.PI) / 180;
        const stepXRad = (-(bSpec.angSpreadX || 0) * Math.PI) / 180;
        for (let k = 0; k < count; k++) {
          if (insts.length >= 180) return;
          const sf = spawnF + k * iv;
          if (sf > tEnd + 0.01) continue;
          let orig = originPos;
          let yaw = baseYawRad;
          if (!orig) {
            const og = this._getBulletOriginAt(bSpec.dmy, sf, bSpec.ground);
            orig = og.pos;
            yaw = og.yaw;
          }
          const offsetIdx = k - (count - 1) * 0.5;
          let aimYaw = yaw;
          if (!originPos && Math.abs(bSpec.v0 || 0) > 0.5 && count === 1 && Math.abs(bSpec.angY || 0) < 12) {
            const aimDist = Math.max(dTarget, 1.8);
            const tx = -Math.sin(yaw) * aimDist - orig[0];
            const tz = -Math.cos(yaw) * aimDist - orig[2];
            const tLen = Math.hypot(tx, tz);
            if (tLen > 0.25) {
              const candYaw = Math.atan2(-tx, -tz);
              let dAng = candYaw - yaw;
              while (dAng > Math.PI) dAng -= Math.PI * 2;
              while (dAng < -Math.PI) dAng += Math.PI * 2;
              if (Math.abs(dAng) <= 1.0) aimYaw = candYaw;
            }
          }
          const yAng = aimYaw + baseYRad + offsetIdx * stepYRad;
          let xAng = bSpec.ground ? 0 : (baseXRad + offsetIdx * stepXRad);
          if (!bSpec.ground && orig[1] < 1.1 && xAng < 0) xAng = Math.max(xAng, -0.04);
          const cpX = Math.cos(xAng);
          const dir = [
            -Math.sin(yAng) * cpX,
            Math.sin(xAng),
            -Math.cos(yAng) * cpX,
          ];
          const spd = Number(bSpec.v0) || 0;
          insts.push({
            spec: bSpec,
            hitKey: `${hitKeyPrefix}_${k}`,
            spawnF: sf,
            yaw: yAng,
            pos: [orig[0], orig[1], orig[2]],
            vel: [dir[0] * spd, dir[1] * spd, dir[2] * spd],
            dir,
            speed: spd,
            distTraveled: 0,
            alive: true,
            hitTriggered: false,
            pts: [[orig[0], orig[1], orig[2]]],
          });
        }
      };

      for (let bi = 0; bi < mv.bullets.length; bi++) {
        expandBullet(mv.bullets[bi], null, 0, mv.bullets[bi].spawnF || 0, `b${bi}`);
      }

      const active = [];
      const trails = [];
      const hitEvents = [];
      const impactBursts = [];
      const dt = 1.0 / 60.0;
      const maxSteps = Math.max(0, Math.ceil(tEnd));

      for (let step = 0; step <= maxSteps; step++) {
        const curF = Math.min(tEnd, step);
        const dtStep = step === 0 ? 0 : Math.min(1.0, tEnd - (step - 1)) * dt;
        for (let ii = 0; ii < insts.length; ii++) {
          const inst = insts[ii];
          if (!inst.alive || curF < inst.spawnF) continue;
          const sp = inst.spec;
          const ageF = curF - inst.spawnF;
          const lifeF = Math.max(4, sp.lifeF || 60);
          const prevPos = [inst.pos[0], inst.pos[1], inst.pos[2]];

          if (dtStep > 0 && ageF > 0) {
            const accelOn = (sp.accelF <= 0 || ageF <= sp.accelF) && Math.abs(sp.accel || 0) > 1e-4;
            if (accelOn) {
              inst.speed += (sp.accel || 0) * dtStep;
            }
            if ((sp.vMax || 0) > 0 && inst.speed > sp.vMax) inst.speed = sp.vMax;
            if ((sp.vMin || 0) > 0 && inst.speed < sp.vMin) inst.speed = sp.vMin;
            const hRate = Number(sp.homing || 0);
            if (hRate > 0 && inst.speed > 0.2) {
              const toEx = 0 - inst.pos[0];
              const toEy = (sp.ground ? inst.pos[1] : 0.95) - inst.pos[1];
              const toEz = -dTarget - inst.pos[2];
              const toLen = Math.hypot(toEx, toEy, toEz);
              if (toLen > 0.15) {
                const maxTurn = (hRate * Math.PI) / 180 * dtStep;
                const nx = toEx / toLen, ny = toEy / toLen, nz = toEz / toLen;
                const dDot = Math.max(-1, Math.min(1, inst.dir[0] * nx + inst.dir[1] * ny + inst.dir[2] * nz));
                const ang = Math.acos(dDot);
                if (ang > 1e-3) {
                  const blend = Math.min(1.0, maxTurn / ang);
                  const bx = inst.dir[0] + (nx - inst.dir[0]) * blend;
                  const by = inst.dir[1] + (ny - inst.dir[1]) * blend;
                  const bz = inst.dir[2] + (nz - inst.dir[2]) * blend;
                  const bl = Math.hypot(bx, by, bz) || 1;
                  inst.dir = [bx / bl, by / bl, bz / bl];
                }
              }
            }
            inst.vel[0] = inst.dir[0] * inst.speed;
            inst.vel[1] = (inst.dir[1] * inst.speed) - (sp.grav || 0) * (ageF * dt);
            inst.vel[2] = inst.dir[2] * inst.speed;
            if (sp.ground) inst.vel[1] = 0;
            inst.pos[0] += inst.vel[0] * dtStep;
            inst.pos[1] += inst.vel[1] * dtStep;
            inst.pos[2] += inst.vel[2] * dtStep;
            if (sp.ground) inst.pos[1] = Math.max(0.08, inst.pos[1]);
            const segStep = Math.hypot(inst.pos[0] - prevPos[0], inst.pos[1] - prevPos[1], inst.pos[2] - prevPos[2]);
            inst.distTraveled += segStep;
            if (segStep > 0.01) {
              inst.dir = [inst.vel[0], inst.vel[1], inst.vel[2]];
              const dl = Math.hypot(inst.dir[0], inst.dir[1], inst.dir[2]) || 1;
              inst.dir = [inst.dir[0] / dl, inst.dir[1] / dl, inst.dir[2] / dl];
              inst.pts.push([inst.pos[0], inst.pos[1], inst.pos[2]]);
            }
          }

          const spreadU = (sp.spreadF || 0) > 0 ? Math.min(1.0, ageF / sp.spreadF) : 1.0;
          const curR = (sp.r0 || 0.25) + ((sp.r1 || sp.r0 || 0.25) - (sp.r0 || 0.25)) * spreadU;
          const cHit = closestSegCylinderPtY(prevPos, inst.pos, 0, -dTarget, 0.0, 1.75);
          const hitsEnemy = !sp.noDmg && cHit.dist <= curR + ENEMY_HURT_R;
          if (hitsEnemy && !inst.hitTriggered) {
            inst.hitTriggered = true;
            const ip = cHit.pt;
            hitEvents.push({
              f: curF,
              wi: 100 + ii,
              impactPt: ip,
              dmgLv: sp.dmgLv,
              kb: sp.kb,
              atkAttr: sp.atkAttr,
              isBullet: true,
            });
            const hvfx = this._resolveBulletVfx(sp, true);
            impactBursts.push({
              pos: [ip[0], ip[1], ip[2]],
              ageF: 0,
              r: Math.max(0.32, Math.min(1.6, curR * 1.15)),
              rgb: hvfx.rgb,
              rgb2: hvfx.rgb2,
              texStem: hvfx.texStem,
              grid: hvfx.grid,
              layers: hvfx.layers,
              isAdditive: hvfx.isAdditive,
              seed: ii * 97 + Math.round(curF * 13),
            });
            if (sp.hitChild) {
              const cy = inst.speed > 0.2 ? Math.atan2(-inst.dir[0], -inst.dir[2]) : (inst.yaw || 0);
              expandBullet(sp.hitChild, ip, cy, curF, `${inst.hitKey}c`);
            }
            if (!sp.pen) {
              inst.alive = false;
              continue;
            }
          }

          const hitFloor = !sp.ground && !sp.penMap && inst.pos[1] <= 0.04 && inst.vel[1] < 0;
          const expired = ageF >= lifeF || inst.distTraveled >= 35.0 || hitFloor;
          if (expired) {
            if (sp.hitChild && !inst.hitTriggered) {
              const cy = inst.speed > 0.2 ? Math.atan2(-inst.dir[0], -inst.dir[2]) : (inst.yaw || 0);
              const sy = hitFloor ? 0.08 : Math.max(0.08, inst.pos[1]);
              expandBullet(sp.hitChild, [inst.pos[0], sy, inst.pos[2]], cy, curF, `${inst.hitKey}c`);
            }
            inst.alive = false;
          }
        }
        // Advance existing impact burst visual ages
        for (const br of impactBursts) br.ageF += (step === 0 ? 0 : 1);
      }

      for (const inst of insts) {
        if (inst.pts.length >= 2 && (!inst.spec.noDmg || (inst.spec.sfxB || 0) > 0)) {
          trails.push({ pts: inst.pts, elem: inst.spec.elem });
        }
        if (inst.alive && tEnd >= inst.spawnF) {
          const sp = inst.spec;
          const ageF = tEnd - inst.spawnF;
          const spreadU = (sp.spreadF || 0) > 0 ? Math.min(1.0, ageF / sp.spreadF) : 1.0;
          const curR = (sp.r0 || 0.25) + ((sp.r1 || sp.r0 || 0.25) - (sp.r0 || 0.25)) * spreadU;
          const vfx = this._resolveBulletVfx(sp, false);
          const isBeam = (sp.angX || 0) >= 60 || (mv.bulletOnly && Math.abs(sp.v0 || 0) < 0.25 && curR <= 1.2);
          const hasBeamChild = Boolean(sp.hitChild && ((sp.hitChild.angX || 0) >= 60 || (sp.hitChild.hitChild && (sp.hitChild.hitChild.angX || 0) >= 60)));
          const isPillar = isBeam || (Math.abs(sp.v0 || 0) < 0.25 && hasBeamChild);
          const isGroundAoe = !isPillar && !vfx.meshStem && (Boolean(sp.ground) || (Math.abs(sp.v0 || 0) < 0.25 && curR >= 0.65));
          active.push({
            pos: inst.pos,
            dir: inst.dir,
            r: curR,
            v0: Number(sp.v0 || 0),
            ageF,
            lifeF: sp.lifeF || 60,
            pts: inst.pts,
            noDmg: Boolean(sp.noDmg),
            hasVfx: Boolean((sp.sfxB || 0) > 0),
            isPillar,
            isGroundAoe,
            hitsEnemy: !sp.noDmg && inst.hitTriggered && distSegCylinderY(inst.pos, inst.pos, 0, -dTarget, 0.0, 1.75) <= curR + ENEMY_HURT_R,
            rgb: vfx.rgb,
            rgb2: vfx.rgb2,
            meshStem: vfx.meshStem,
            texStem: vfx.texStem,
            grid: vfx.grid,
            layers: vfx.layers,
            isAdditive: vfx.isAdditive,
            seed: active.length * 131 + Math.round(inst.spawnF * 7),
          });
        }
      }

      const res = {
        active,
        trails,
        hitEvents,
        impactBursts: impactBursts.filter((b) => b.ageF <= 16),
      };
      this._bulletSimCache = { key: cKey, res };
      return res;
    }

    _scanFirst3dHit() {
      const mv = this.moveMeta;
      const ev = this.evalRes;
      if (!this.skeleton || !this.clip || !mv || !ev || !this.animWorld.length) {
        return { firstHitF: null, impactPt: null, hitEvents: [], hitFrames: [] };
      }
      const dTarget = ev.dTarget || 1.0;
      const [locBase, locTip] = this._getWeaponSegmentLocal();
      const hitR = mv.hitR || 0.34;
      const mode = this.opts.turnMode || (this.opts.previewTurn ? "turn" : "straight");
      const da3d = this._compute3dDeadAngle();
      const targetDeg = (da3d && (da3d.framesSaved > 0 || da3d.missRecovery)) ? da3d.bestTheta : 0;
      const pairedFlag = this._shouldShowLeftWeapon() ? 1 : 0;
      const key = `${this.clip.hkx}|${mv.aid}|${dTarget.toFixed(3)}|${mode}|${targetDeg}|${locBase[1].toFixed(3)}|${locTip[1].toFixed(3)}|${hitR.toFixed(3)}|${pairedFlag}`;
      if (this._hitScanCache && this._hitScanCache.key === key) {
        return this._hitScanCache.res;
      }
      const wins = mv.bulletOnly ? [] : this._getHitWindows(mv);
      const thresh = hitR + ENEMY_HURT_R;
      const hitEvents = [];
      for (let wi = 0; wi < wins.length; wi++) {
        const [wStart, wEnd] = wins[wi];
        for (let f = wStart; f <= wEnd; f++) {
          this._evaluateClipInto(this.clip, f, null, this._scanTmpWorld);
          const yaw = this._getPlayerYawRad(f);
          const pRot = yaw !== 0 ? m4RotateY(yaw) : null;
          const atts = this._getWeaponAttachMatrices(pRot, this._scanTmpWorld);
          let hitFound = null;
          for (const att of atts) {
            const pA = transformPt(att.glMat, locBase);
            const pB = transformPt(att.glMat, locTip);
            const c = closestSegCylinderPtY(pA, pB, 0, -dTarget, 0.0, 1.75);
            if (c.dist <= thresh) {
              hitFound = c.pt;
              break;
            }
          }
          if (hitFound) {
            if (!hitEvents.length || (f - hitEvents[hitEvents.length - 1].f) >= 4) {
              hitEvents.push({ f, wi, impactPt: hitFound });
            }
            break;
          }
        }
      }
      if (Array.isArray(mv.bullets) && mv.bullets.length) {
        const bSimFull = this._simulateBulletsAt(mv.totalF || 120);
        for (const bhe of bSimFull.hitEvents) {
          if (!hitEvents.some((h) => Math.abs(h.f - bhe.f) < 4)) {
            hitEvents.push(bhe);
          }
        }
        hitEvents.sort((a, b) => a.f - b.f);
      }
      const res = {
        firstHitF: hitEvents.length ? hitEvents[0].f : null,
        impactPt: hitEvents.length ? hitEvents[0].impactPt : null,
        hitEvents,
        hitFrames: hitEvents.map((h) => h.f),
      };
      this._hitScanCache = { key, res };
      return res;
    }

    getHitReactionState() {
      const scan = this._scanFirst3dHit();
      const mv = this.moveMeta;
      const er = this._enemyReact;
      const usePersist = Boolean(er && er.active && !er.returningToIdle);
      const dmgLv = usePersist ? er.dmgLv : (mv && mv.dmgLv !== undefined ? mv.dmgLv : 1);
      const hasTriggered = Boolean(er && ((er.triggeredKeys && er.triggeredKeys.size > 0) || er.triggeredKey));
      let latestHe = null;
      if (scan.hitEvents && scan.hitEvents.length) {
        for (const he of scan.hitEvents) {
          if (this.t60 >= he.f) latestHe = he;
        }
      } else if (scan.firstHitF !== null && this.t60 >= scan.firstHitF) {
        latestHe = { f: scan.firstHitF, wi: 0, impactPt: scan.impactPt };
      }
      const singleHit = Boolean(!this.opts.playing && !hasTriggered && latestHe);
      const isHitNow = usePersist || singleHit;
      const elapsedF = usePersist ? Math.max(0, er.curF) : (singleHit ? Math.max(0, this.t60 - latestHe.f) : 0);
      const curYawDeg = Math.round((this._getPlayerYawRad(this.t60) * 180) / Math.PI);
      const da3d = this._compute3dDeadAngle();
      const win = this._getTurnWindow(da3d);
      const targetDeg = (da3d && (da3d.framesSaved > 0 || da3d.missRecovery)) ? da3d.bestTheta : 0;
      return {
        firstHitF: scan.firstHitF,
        hitFrames: scan.hitFrames || (scan.firstHitF !== null ? [scan.firstHitF] : []),
        isHitNow,
        elapsedF,
        dmgLv,
        curYawDeg,
        targetDeg,
        turnStartF: win.turnStartF,
        turnEndF: win.turnEndF,
        turnDir: da3d.turnDir,
        turnDeg3d: da3d.turnDeg,
        framesSaved3d: da3d.framesSaved,
        missRecovery3d: Boolean(da3d.missRecovery),
        missRecoveryAvailable3d: Boolean(da3d.missRecoveryAvailable),
        missRecoveryF3d: da3d.missRecoveryF ?? null,
        missRecoveryDeg3d: da3d.missRecoveryDeg || 0,
        missRecoveryDir3d: da3d.missRecoveryDir || "Straight",
        bestHitF3d: da3d.bestHitF,
        straightHitF3d: da3d.straightHitF,
      };
    }

    _pushCapsuleWireframe(verts, pA, pB, r) {
      let dx = pB[0] - pA[0], dy = pB[1] - pA[1], dz = pB[2] - pA[2];
      const len = Math.hypot(dx, dy, dz) || 1e-4;
      dx /= len; dy /= len; dz /= len;
      let ux = 0, uy = 1, uz = 0;
      if (Math.abs(dy) > 0.9) { ux = 1; uy = 0; }
      let sx = dy * uz - dz * uy, sy = dz * ux - dx * uz, sz = dx * uy - dy * ux;
      const sl = Math.hypot(sx, sy, sz) || 1;
      sx /= sl; sy /= sl; sz /= sl;
      const tx = sy * dz - sz * dy, ty = sz * dx - sx * dz, tz = sx * dy - sy * dx;

      const drawCircle = (center, nx, ny, nz, bx, by, bz, rad) => {
        const seg = 16;
        for (let i = 0; i < seg; i++) {
          const a0 = (i / seg) * Math.PI * 2, a1 = ((i + 1) / seg) * Math.PI * 2;
          const c0 = Math.cos(a0), s0 = Math.sin(a0), c1 = Math.cos(a1), s1 = Math.sin(a1);
          verts.push(
            center[0] + (nx * c0 + bx * s0) * rad, center[1] + (ny * c0 + by * s0) * rad, center[2] + (nz * c0 + bz * s0) * rad,
            center[0] + (nx * c1 + bx * s1) * rad, center[1] + (ny * c1 + by * s1) * rad, center[2] + (nz * c1 + bz * s1) * rad
          );
        }
      };

      for (const t of [0.0, 0.25, 0.5, 0.75, 1.0]) {
        const c = [pA[0] + (pB[0] - pA[0]) * t, pA[1] + (pB[1] - pA[1]) * t, pA[2] + (pB[2] - pA[2]) * t];
        drawCircle(c, sx, sy, sz, tx, ty, tz, r);
      }
      for (const [bx, by, bz] of [[sx, sy, sz], [tx, ty, tz]]) {
        verts.push(
          pA[0] + bx * r, pA[1] + by * r, pA[2] + bz * r, pB[0] + bx * r, pB[1] + by * r, pB[2] + bz * r,
          pA[0] - bx * r, pA[1] - by * r, pA[2] - bz * r, pB[0] - bx * r, pB[1] - by * r, pB[2] - bz * r
        );
        const capSeg = 8;
        for (let i = 0; i < capSeg; i++) {
          const a0 = (i / capSeg) * Math.PI, a1 = ((i + 1) / capSeg) * Math.PI;
          const c0 = Math.cos(a0), s0 = Math.sin(a0), c1 = Math.cos(a1), s1 = Math.sin(a1);
          verts.push(
            pA[0] + (bx * c0 - dx * s0) * r, pA[1] + (by * c0 - dy * s0) * r, pA[2] + (bz * c0 - dz * s0) * r,
            pA[0] + (bx * c1 - dx * s1) * r, pA[1] + (by * c1 - dy * s1) * r, pA[2] + (bz * c1 - dz * s1) * r,
            pB[0] + (bx * c0 + dx * s0) * r, pB[1] + (by * c0 + dy * s0) * r, pB[2] + (bz * c0 + dz * s0) * r,
            pB[0] + (bx * c1 + dx * s1) * r, pB[1] + (by * c1 + dy * s1) * r, pB[2] + (bz * c1 + dz * s1) * r
          );
        }
      }
      verts.push(pA[0], pA[1], pA[2], pB[0], pB[1], pB[2]);
    }

    _pushEnemyHurtRing(verts, cx, cz, r, y = 0.015) {
      const seg = 24;
      for (let i = 0; i < seg; i++) {
        const a0 = (i / seg) * Math.PI * 2, a1 = ((i + 1) / seg) * Math.PI * 2;
        verts.push(cx + Math.cos(a0) * r, y, cz + Math.sin(a0) * r, cx + Math.cos(a1) * r, y, cz + Math.sin(a1) * r);
      }
    }

    _drawLines(verts, color) {
      if (!verts || !verts.length) return;
      const gl = this.gl;
      gl.bindVertexArray(this.dynLineVao);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.dynLineVbo);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(verts), gl.DYNAMIC_DRAW);
      gl.uniform4f(this.uLine.color, color[0], color[1], color[2], color[3]);
      gl.drawArrays(gl.LINES, 0, verts.length / 3);
      gl.bindVertexArray(null);
    }

    _drawSolidCapsule(pA, pB, r, rgb, opacity) {
      const gl = this.gl;
      const verts = buildSolidCapsuleTris(pA, pB, r);
      if (!verts.length) return;
      gl.depthMask(false);
      gl.uniform1i(this.uMesh.skinned, 0);
      gl.uniform1i(this.uMesh.hasTex, 0);
      gl.uniform1i(this.uMesh.hasNorm, 0);
      gl.uniform1i(this.uMesh.hasMetal, 0);
      gl.uniform1i(this.uMesh.unlit, 1);
      gl.uniformMatrix4fv(this.uMesh.model, false, m4Identity());
      gl.uniform3f(this.uMesh.baseColor, rgb[0], rgb[1], rgb[2]);
      gl.uniform3f(this.uMesh.tint, 1.0, 1.0, 1.0);
      gl.uniform1f(this.uMesh.opacity, opacity);
      gl.bindVertexArray(this.solidCapVao);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.solidCapVbo);
      gl.bufferData(gl.ARRAY_BUFFER, verts, gl.DYNAMIC_DRAW);
      gl.drawArrays(gl.TRIANGLES, 0, verts.length / 3);
      gl.bindVertexArray(null);
      gl.uniform1i(this.uMesh.unlit, 0);
      gl.depthMask(true);
    }

    render() {
      const gl = this.gl;
      if (!gl || !this.canvas) return;
      const dpr = Math.min(2.0, window.devicePixelRatio || 1);
      const cw = Math.max(120, Math.floor(this.canvas.clientWidth * dpr));
      const ch = Math.max(120, Math.floor(this.canvas.clientHeight * dpr));
      if (this.canvas.width !== cw || this.canvas.height !== ch) {
        this.canvas.width = cw;
        this.canvas.height = ch;
      }
      gl.viewport(0, 0, cw, ch);
      gl.clearColor(0.06, 0.055, 0.05, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.disable(gl.CULL_FACE);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

      const t = this.cam.target;
      const cp = Math.cos(this.cam.pitch), sp = Math.sin(this.cam.pitch);
      const cy = Math.cos(this.cam.yaw), sy = Math.sin(this.cam.yaw);
      const eye = [
        t[0] + this.cam.dist * cp * sy,
        t[1] + this.cam.dist * sp,
        t[2] + this.cam.dist * cp * cy,
      ];
      const view = m4LookAt(eye, t, [0, 1, 0]);
      const proj = m4Perspective(0.66, cw / ch, 0.05, 50.0);
      const viewProj = m4Mul(proj, view);

      // 1. Floor grid
      gl.useProgram(this.lineProg);
      gl.uniformMatrix4fv(this.uLine.viewProj, false, viewProj);
      gl.bindVertexArray(this.gridVao);
      gl.uniform4f(this.uLine.color, 0.65, 0.56, 0.38, 0.24);
      gl.drawArrays(gl.LINES, 0, this.gridCount);
      gl.bindVertexArray(null);

      // Compute hitbox state early so enemy highlights on hit
      const mv = this.moveMeta;
      const ev = this.evalRes;
      const wins = this._getHitWindows(mv);
      const hitStart = wins[0][0];
      const fRound = Math.round(this.t60);
      const isActiveFrame = Boolean(mv && wins.some(([ws, we]) => fRound >= ws && fRound <= we));
      const hitR = mv ? (mv.hitR || 0.34) : 0.34;
      const [locBase, locTip] = this._getWeaponSegmentLocal();
      const curYawRad = this._getPlayerYawRad(this.t60);
      const playerRot = curYawRad !== 0 ? m4RotateY(curYawRad) : null;
      const dTarget = ev ? ev.dTarget : 1.0;
      const attaches = this._getWeaponAttachMatrices(playerRot, this.animWorld);
      let curHitsEnemy = false;
      if (isActiveFrame && attaches.length) {
        for (const att of attaches) {
          const pA = transformPt(att.glMat, locBase);
          const pB = transformPt(att.glMat, locTip);
          if (distSegCylinderY(pA, pB, 0, -dTarget, 0.0, 1.75) <= hitR + ENEMY_HURT_R) {
            curHitsEnemy = true;
          }
        }
      }
      const hitScan = this._scanFirst3dHit();

      // 2. Character, Weapon & Low-Poly Enemy Clone 3D meshes
      gl.useProgram(this.meshProg);
      gl.uniform1i(this.uMesh.tex, 0);
      gl.uniform1i(this.uMesh.normTex, 1);
      gl.uniform1i(this.uMesh.metalTex, 2);
      gl.uniform1i(this.uMesh.detailAlbTex, 3);
      gl.uniform1i(this.uMesh.detailNormTex, 4);
      gl.uniform1i(this.uMesh.unlit, 0);
      gl.uniformMatrix4fv(this.uMesh.viewProj, false, viewProj);
      gl.uniform3f(this.uMesh.camPos, eye[0], eye[1], eye[2]);
      gl.uniform1f(this.uMesh.opacity, 1.0);

      const bindUnit = (unitConst, ent, hasLoc) => {
        const ready = Boolean(ent && ent.ready && ent.tex);
        gl.uniform1i(hasLoc, ready ? 1 : 0);
        if (ready) {
          gl.activeTexture(unitConst);
          gl.bindTexture(gl.TEXTURE_2D, ent.tex);
        }
        return ready;
      };
      const bindPartMaps = (p) => {
        bindUnit(gl.TEXTURE0, p.texEnt, this.uMesh.hasTex);
        bindUnit(gl.TEXTURE1, p.normEnt, this.uMesh.hasNorm);
        bindUnit(gl.TEXTURE2, p.metalEnt, this.uMesh.hasMetal);
        bindUnit(gl.TEXTURE3, p.detailAlbEnt, this.uMesh.hasDetailAlb);
        bindUnit(gl.TEXTURE4, p.detailNormEnt, this.uMesh.hasDetailNorm);
        const ds = p.detailScale || [1.0, 1.0];
        gl.uniform2f(this.uMesh.detailScale, ds[0], ds[1]);
        gl.uniform1f(this.uMesh.detailMult, p.detailMult || 1.0);
      };

      // Player Character (rotates smoothly into turn when View Turn is enabled)
      const playerModel = playerRot ? m4Mul(playerRot, M_ER_TO_GL) : M_ER_TO_GL;
      gl.uniformMatrix4fv(this.uMesh.bones, false, this.skinMats);
      gl.uniformMatrix4fv(this.uMesh.model, false, playerModel);
      gl.uniform3f(this.uMesh.tint, 1.0, 1.0, 1.0);
      gl.uniform1f(this.uMesh.rimBoost, 0.0);
      gl.uniform3f(this.uMesh.rimColor, 0.22, 0.24, 0.28);
      const bodyList = this.charGpuParts.length ? this.charGpuParts : (this.fallbackBodyGpu ? [this.fallbackBodyGpu] : []);
      for (const p of bodyList) {
        const sh = SLOT_SHADING[p.slot] || SLOT_SHADING.body;
        gl.uniform1i(this.uMesh.skinned, p.skinned ? 1 : 0);
        bindPartMaps(p);
        gl.uniform3f(this.uMesh.baseColor, sh.color[0], sh.color[1], sh.color[2]);
        gl.uniform1f(this.uMesh.metal, sh.metal);
        gl.bindVertexArray(p.vao);
        gl.drawElements(gl.TRIANGLES, p.count, p.idxType, 0);
      }

      // Weapon Mesh(es)
      const wepList = this.wepGpuParts.length ? this.wepGpuParts : (this.fallbackWepGpu ? [this.fallbackWepGpu] : []);
      if (wepList.length && attaches.length) {
        const wSh = SLOT_SHADING.weapon;
        for (const wMesh of wepList) {
          bindPartMaps(wMesh);
          gl.uniform3f(this.uMesh.baseColor, wSh.color[0], wSh.color[1], wSh.color[2]);
          gl.uniform1f(this.uMesh.metal, wSh.metal);
          gl.bindVertexArray(wMesh.vao);
          if (wMesh.bodySkinned) {
            gl.uniform1i(this.uMesh.skinned, 1);
            gl.uniformMatrix4fv(this.uMesh.bones, false, this.skinMats);
            gl.uniformMatrix4fv(this.uMesh.model, false, playerModel);
            gl.drawElements(gl.TRIANGLES, wMesh.count, wMesh.idxType, 0);
          } else {
            gl.uniform1i(this.uMesh.skinned, 0);
            for (const att of attaches) {
              gl.uniformMatrix4fv(this.uMesh.model, false, att.glMat);
              gl.drawElements(gl.TRIANGLES, wMesh.count, wMesh.idxType, 0);
            }
          }
        }
      }

      // Enemy Low-Poly Clone of Player at (0, 0, -dTarget - kbSlide) facing back (+Z), playing real stun anim on hit
      let enemyZ = -dTarget;
      const er = this._enemyReact;
      const persistActive = Boolean(er && er.active);
      const hasTriggered = Boolean(er && ((er.triggeredKeys && er.triggeredKeys.size > 0) || er.triggeredKey));
      let latestHe = null;
      if (hitScan.hitEvents && hitScan.hitEvents.length) {
        for (const he of hitScan.hitEvents) {
          if (this.t60 >= he.f) latestHe = he;
        }
      } else if (hitScan.firstHitF !== null && this.t60 >= hitScan.firstHitF) {
        latestHe = { f: hitScan.firstHitF, wi: 0, impactPt: hitScan.impactPt };
      }
      const singleReactActive = Boolean(!this.opts.playing && !hasTriggered && latestHe);
      const reactActive = persistActive ? !er.returningToIdle : singleReactActive;
      const reactF = persistActive ? er.curF : (singleReactActive ? Math.max(0, this.t60 - latestHe.f) : 0);
      const flashActive = persistActive ? (er.hitFlashF > 0) : (singleReactActive && reactF <= 6.0);
      const ringFlash = persistActive ? (er.hitFlashF > 0) : (singleReactActive && reactF <= 8.0);
      if (this.opts.showEnemy && mv) {
        const enemyParts = this.enemyGpuParts.length
          ? this.enemyGpuParts
          : (this.charGpuParts.length ? this.charGpuParts : (this.fallbackBodyGpu ? [this.fallbackBodyGpu] : []));
        if (persistActive) {
          const toClip = er.clip || this.idleClip;
          if (er.fromClip && er.blendDur > 0 && er.blendF < er.blendDur && toClip) {
            const w = Math.max(0, Math.min(1, er.blendF / er.blendDur));
            const maxF = Math.max(0, (er.clip?.total60 || 60) - 1);
            this._evaluateBlendedInto(er.fromClip, er.fromF, toClip, Math.min(er.curF, maxF), w, this.enemySkinMats, null);
          } else if (toClip) {
            const maxF = Math.max(0, (toClip.total60 || 60) - 1);
            this._evaluateClipInto(toClip, Math.min(er.curF, maxF), this.enemySkinMats, null);
          } else {
            this.enemySkinMats.set(this.idleSkinMats);
          }
          enemyZ = -dTarget - er.kbCur;
        } else if (singleReactActive) {
          const dlKey = String(mv.dmgLv !== undefined ? mv.dmgLv : 1);
          const rHkx = this.reactionMap[dlKey] || this.reactionMap["1"];
          const rClip = rHkx ? this.reactionClips[rHkx] : null;
          if (rClip) {
            const clampedReact = Math.min(reactF, Math.max(0, (rClip.total60 || 60) - 1));
            this._evaluateClipInto(rClip, clampedReact, this.enemySkinMats, null);
          } else {
            this.enemySkinMats.set(this.idleSkinMats);
          }
          const kbMax = Math.min(0.55, Math.max(0.08, (mv.kb || 0.25) * 0.22 + ((mv.dmgLv || 1) >= 3 ? 0.14 : 0.0)));
          const uKb = Math.min(1.0, reactF / 16.0);
          const kbSlide = kbMax * (1.0 - Math.pow(1.0 - uKb, 3.0));
          enemyZ = -dTarget - kbSlide;
        } else {
          this.enemySkinMats.set(this.idleSkinMats);
        }
        const enemyRot = m4Mul(m4Translate(0, 0, enemyZ), m4RotateY(Math.PI));
        const enemyModel = m4Mul(enemyRot, M_ER_TO_GL);
        gl.uniformMatrix4fv(this.uMesh.bones, false, this.enemySkinMats);
        gl.uniformMatrix4fv(this.uMesh.model, false, enemyModel);
        if (curHitsEnemy || flashActive) {
          gl.uniform3f(this.uMesh.tint, 1.55, 0.42, 0.38);
          gl.uniform1f(this.uMesh.rimBoost, 0.85);
          gl.uniform3f(this.uMesh.rimColor, 1.0, 0.18, 0.12);
        } else if (reactActive) {
          gl.uniform3f(this.uMesh.tint, 1.24, 0.56, 0.46);
          gl.uniform1f(this.uMesh.rimBoost, 0.48);
          gl.uniform3f(this.uMesh.rimColor, 0.92, 0.24, 0.12);
        } else {
          gl.uniform3f(this.uMesh.tint, 1.10, 0.52, 0.50);
          gl.uniform1f(this.uMesh.rimBoost, 0.35);
          gl.uniform3f(this.uMesh.rimColor, 0.75, 0.08, 0.06);
        }
        for (const p of enemyParts) {
          const sh = SLOT_SHADING[p.slot] || SLOT_SHADING.body;
          gl.uniform1i(this.uMesh.skinned, p.skinned ? 1 : 0);
          bindPartMaps(p);
          gl.uniform3f(this.uMesh.baseColor, sh.color[0], sh.color[1], sh.color[2]);
          gl.uniform1f(this.uMesh.metal, sh.metal);
          gl.bindVertexArray(p.vao);
          gl.drawElements(gl.TRIANGLES, p.count, p.idxType, 0);
        }
      }

      gl.bindVertexArray(null);
      gl.activeTexture(gl.TEXTURE4);
      gl.bindTexture(gl.TEXTURE_2D, null);
      gl.activeTexture(gl.TEXTURE3);
      gl.bindTexture(gl.TEXTURE_2D, null);
      gl.activeTexture(gl.TEXTURE2);
      gl.bindTexture(gl.TEXTURE_2D, null);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, null);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, null);

      // 3. DSAnimStudio Wireframe Hitboxes, Trail, Turn Arc, Impact Starburst, Ghost & Enemy Hurtbox Ring
      gl.useProgram(this.lineProg);
      gl.uniformMatrix4fv(this.uLine.viewProj, false, viewProj);

      if (this.opts.showEnemy && mv) {
        const ringVerts = [];
        this._pushEnemyHurtRing(ringVerts, 0, enemyZ, ENEMY_HURT_R, 0.015);
        this._drawLines(
          ringVerts,
          (curHitsEnemy || ringFlash) ? [1.0, 0.72, 0.28, 0.96] : [0.92, 0.38, 0.36, 0.56]
        );
        const torsoRingVerts = [];
        this._pushEnemyHurtRing(torsoRingVerts, 0, enemyZ, ENEMY_HURT_R, 0.95);
        this._drawLines(
          torsoRingVerts,
          (curHitsEnemy || ringFlash) ? [1.0, 0.72, 0.28, 0.78] : [0.92, 0.38, 0.36, 0.28]
        );
      }

      const da3d = this._compute3dDeadAngle();
      const targetDeg = (da3d && (da3d.framesSaved > 0 || da3d.missRecovery)) ? da3d.bestTheta : 0;
      const tMode = this.opts.turnMode || (this.opts.previewTurn ? "turn" : "straight");

      if (tMode !== "straight" && targetDeg !== 0) {
        const turnLines = [];
        const cFwd = transformPt(m4RotateY(curYawRad), [0, 0.036, -1.12]);
        const cL = transformPt(m4RotateY(curYawRad), [-0.09, 0.036, -0.94]);
        const cR = transformPt(m4RotateY(curYawRad), [0.09, 0.036, -0.94]);
        turnLines.push(
          0, 0.036, 0, cFwd[0], cFwd[1], cFwd[2],
          cFwd[0], cFwd[1], cFwd[2], cL[0], cL[1], cL[2],
          cFwd[0], cFwd[1], cFwd[2], cR[0], cR[1], cR[2]
        );
        const targetRad = (targetDeg * Math.PI) / 180;
        const arcSeg = 14;
        for (let i = 0; i < arcSeg; i++) {
          const r0 = (i / arcSeg) * targetRad;
          const r1 = ((i + 1) / arcSeg) * targetRad;
          const p0 = transformPt(m4RotateY(r0), [0, 0.03, -0.82]);
          const p1 = transformPt(m4RotateY(r1), [0, 0.03, -0.82]);
          turnLines.push(p0[0], p0[1], p0[2], p1[0], p1[1], p1[2]);
        }
        gl.disable(gl.DEPTH_TEST);
        this._drawLines(turnLines, [1.0, 0.85, 0.35, 0.45]);
        gl.enable(gl.DEPTH_TEST);
        this._drawLines(turnLines, [1.0, 0.86, 0.38, 0.92]);
      }

      if (this.opts.showTrail && da3d && da3d.rawSegs && da3d.rawSegs.length) {
        const trLines = [];
        const steps = da3d.rawSegs;
        const rfList = da3d.rawFrames || [];
        let prevTipR = null;
        let prevTipL = null;
        let prevWi = 0;
        for (let i = 0; i < steps.length; i++) {
          const rf = rfList[i];
          const frameF = rf ? rf.f : (hitStart + i);
          const wi = rf ? rf.wi : 0;
          if (wi !== prevWi) {
            prevTipR = null;
            prevTipL = null;
            prevWi = wi;
          }
          const rotAtI = (tMode === "preturn" && targetDeg !== 0)
            ? m4RotateY((targetDeg * Math.PI) / 180)
            : (tMode === "turn" ? (() => { const y = this._getPlayerYawRad(frameF); return y !== 0 ? m4RotateY(y) : null; })() : null);
          for (const seg of steps[i]) {
            const p0 = rotAtI ? transformPt(rotAtI, seg.pA) : seg.pA;
            const p1 = rotAtI ? transformPt(rotAtI, seg.pB) : seg.pB;
            trLines.push(p0[0], p0[1], p0[2], p1[0], p1[1], p1[2]);
            if (seg.isLeft) {
              if (prevTipL) trLines.push(prevTipL[0], prevTipL[1], prevTipL[2], p1[0], p1[1], p1[2]);
              prevTipL = p1;
            } else {
              if (prevTipR) trLines.push(prevTipR[0], prevTipR[1], prevTipR[2], p1[0], p1[1], p1[2]);
              prevTipR = p1;
            }
          }
        }
        gl.disable(gl.DEPTH_TEST);
        this._drawLines(trLines, [0.95, 0.72, 0.25, 0.42]);
        gl.enable(gl.DEPTH_TEST);
      }

      if (this.opts.showHitbox && isActiveFrame && attaches.length) {
        for (const att of attaches) {
          const pA = transformPt(att.glMat, locBase);
          const pB = transformPt(att.glMat, locTip);
          const capLines = [];
          this._pushCapsuleWireframe(capLines, pA, pB, hitR);
          const col = att.isLeft
            ? [0.42, 0.72, 1.0, 0.96]
            : (curHitsEnemy ? [1.0, 0.90, 0.36, 1.0] : [1.0, 0.58, 0.16, 0.96]);
          gl.disable(gl.DEPTH_TEST);
          this._drawLines(capLines, [col[0], col[1], col[2], 0.32]);
          gl.enable(gl.DEPTH_TEST);
          this._drawLines(capLines, col);
        }
      }

      const activeImpactPt = persistActive ? (er.impactPt || hitScan.impactPt) : (latestHe ? latestHe.impactPt : hitScan.impactPt);
      if (this.opts.showEnemy && reactActive && reactF <= 8.0 && activeImpactPt) {
        const ip = activeImpactPt;
        const rStar = 0.20 + 0.015 * reactF;
        const dStar = rStar * 0.65;
        const sLines = [
          ip[0] - rStar, ip[1], ip[2], ip[0] + rStar, ip[1], ip[2],
          ip[0], ip[1] - rStar, ip[2], ip[0], ip[1] + rStar, ip[2],
          ip[0], ip[1], ip[2] - rStar, ip[0], ip[1], ip[2] + rStar,
          ip[0] - dStar, ip[1] - dStar, ip[2] - dStar, ip[0] + dStar, ip[1] + dStar, ip[2] + dStar,
          ip[0] - dStar, ip[1] + dStar, ip[2] + dStar, ip[0] + dStar, ip[1] - dStar, ip[2] - dStar,
          ip[0] + dStar, ip[1] - dStar, ip[2] + dStar, ip[0] - dStar, ip[1] + dStar, ip[2] - dStar,
        ];
        const aStar = Math.max(0.25, 1.0 - reactF / 9.0);
        gl.disable(gl.DEPTH_TEST);
        this._drawLines(sLines, [1.0, 0.92, 0.48, aStar]);
        gl.enable(gl.DEPTH_TEST);
      }

      if (this.opts.showGhost && da3d && (da3d.framesSaved > 0 || da3d.missRecovery) && da3d.ghostSegs && da3d.ghostSegs.length) {
        const alphaRad = (da3d.bestTheta * Math.PI) / 180;
        const rotM = m4RotateY(alphaRad);
        const gFwd = transformPt(rotM, [0, 0.03, -1.25]);
        const gL = transformPt(rotM, [-0.11, 0.03, -1.04]);
        const gR = transformPt(rotM, [0.11, 0.03, -1.04]);
        const ghLines = [];
        for (const seg of da3d.ghostSegs) {
          this._pushCapsuleWireframe(ghLines, seg.pA, seg.pB, hitR);
        }
        ghLines.push(
          0, 0.03, 0, gFwd[0], gFwd[1], gFwd[2],
          gFwd[0], gFwd[1], gFwd[2], gL[0], gL[1], gL[2],
          gFwd[0], gFwd[1], gFwd[2], gR[0], gR[1], gR[2]
        );
        gl.disable(gl.DEPTH_TEST);
        this._drawLines(ghLines, [0.32, 0.94, 0.52, 0.30]);
        gl.enable(gl.DEPTH_TEST);
        this._drawLines(ghLines, [0.36, 0.94, 0.55, 0.90]);
      }

      // 4. Bullets & Skill VFX: Wireframe Hitboxes, Trajectory Trails & Additive Hybrid Game VFX
      const hasBullets = Boolean(mv && Array.isArray(mv.bullets) && mv.bullets.length);
      const bSim = hasBullets ? this._simulateBulletsAt(this.t60) : { active: [], trails: [], hitEvents: [], impactBursts: [] };
      const moveVfxActive = this._collectActiveMoveVfx(this.t60);
      if (hasBullets && this.opts.showHitbox) {
        for (const tr of bSim.trails) {
          const tVerts = [];
          for (let i = 0; i + 1 < tr.pts.length; i++) {
            const a = tr.pts[i], b = tr.pts[i + 1];
            tVerts.push(a[0], a[1], a[2], b[0], b[1], b[2]);
          }
          const tRgb = ELEM_RGB[tr.elem || "magic"] || ELEM_RGB.magic;
          this._drawLines(tVerts, [tRgb[0], tRgb[1], tRgb[2], 0.42]);
        }
        for (const ab of bSim.active) {
          if (ab.noDmg) continue;
          const sVerts = [];
          this._pushSphereWireframe(sVerts, ab.pos, ab.r);
          const col = ab.hitsEnemy ? [1.0, 0.90, 0.36, 1.0] : [ab.rgb[0], ab.rgb[1], ab.rgb[2], 0.92];
          gl.disable(gl.DEPTH_TEST);
          this._drawLines(sVerts, [col[0], col[1], col[2], 0.28]);
          gl.enable(gl.DEPTH_TEST);
          this._drawLines(sVerts, col);
        }
      }
      const bulletVfxItems = bSim.active.filter((ab) => !ab.noDmg || ab.hasVfx);
      if (this.opts.showBulletVfx && (bulletVfxItems.length || moveVfxActive.length || bSim.impactBursts.length) && this.vfxSpriteProg) {
        const camFwd = [eye[0] - t[0], eye[1] - t[1], eye[2] - t[2]];
        const cfl = Math.hypot(camFwd[0], camFwd[1], camFwd[2]) || 1;
        camFwd[0] /= cfl; camFwd[1] /= cfl; camFwd[2] /= cfl;
        let camRight = [camFwd[2], 0, -camFwd[0]];
        const crl = Math.hypot(camRight[0], camRight[1], camRight[2]) || 1;
        camRight = [camRight[0] / crl, 0, camRight[2] / crl];
        const camUp = [
          camFwd[1] * camRight[2] - camFwd[2] * camRight[1],
          camFwd[2] * camRight[0] - camFwd[0] * camRight[2],
          camFwd[0] * camRight[1] - camFwd[1] * camRight[0],
        ];
        gl.depthMask(false);
        const setBlend = (isAdd) => {
          gl.blendFunc(gl.SRC_ALPHA, isAdd ? gl.ONE : gl.ONE_MINUS_SRC_ALPHA);
        };
        const bindVfxTex = (stem, uni) => {
          const tEnt = stem ? this.vfxTexs.get(stem) : null;
          const hasTex = Boolean(tEnt && tEnt.ready && tEnt.tex);
          gl.uniform1i(uni.hasTex, hasTex ? 1 : 0);
          if (hasTex) {
            gl.activeTexture(gl.TEXTURE0);
            gl.bindTexture(gl.TEXTURE_2D, tEnt.tex);
          }
          return hasTex;
        };
        const drawMeshObj = (vao, count, idxType, modelMat, texStem, rgb, rgb2, alpha, scroll, shapeMode, isAdd = true) => {
          if (!this.vfxMeshProg || !vao || !count) return;
          setBlend(isAdd);
          gl.useProgram(this.vfxMeshProg);
          gl.uniformMatrix4fv(this.uVfxMesh.viewProj, false, viewProj);
          gl.uniform1i(this.uVfxMesh.tex, 0);
          bindVfxTex(texStem, this.uVfxMesh);
          gl.uniformMatrix4fv(this.uVfxMesh.model, false, modelMat);
          gl.uniform3f(this.uVfxMesh.color, rgb[0], rgb[1], rgb[2]);
          gl.uniform3f(this.uVfxMesh.color2, rgb2[0], rgb2[1], rgb2[2]);
          gl.uniform2f(this.uVfxMesh.uvScroll, scroll[0], scroll[1]);
          gl.uniform1f(this.uVfxMesh.shapeMode, shapeMode);
          gl.uniform1f(this.uVfxMesh.alpha, alpha);
          gl.uniform3f(this.uVfxMesh.camPos, eye[0], eye[1], eye[2]);
          gl.bindVertexArray(vao);
          gl.drawElements(gl.TRIANGLES, count, idxType, 0);
        };

        let spriteBound = false;
        const beginSprites = () => {
          if (spriteBound) return;
          spriteBound = true;
          gl.useProgram(this.vfxSpriteProg);
          gl.uniformMatrix4fv(this.uVfxSprite.viewProj, false, viewProj);
          gl.uniform3f(this.uVfxSprite.right, camRight[0], camRight[1], camRight[2]);
          gl.uniform3f(this.uVfxSprite.up, camUp[0], camUp[1], camUp[2]);
          gl.uniform1i(this.uVfxSprite.tex, 0);
          gl.bindVertexArray(this.vfxQuadVao);
        };
        const drawSprite = (pos, sz, scX, scY, rot, stem, grid, frameF, rgb, alpha, isAdd = true) => {
          beginSprites();
          setBlend(isAdd);
          const clampSz = Math.max(0.04, Math.min(0.42, sz));
          bindVfxTex(stem, this.uVfxSprite);
          const gCols = Math.max(1, Number((grid && grid[0]) || 1));
          const gRows = Math.max(1, Number((grid && grid[1]) || 1));
          gl.uniform3f(this.uVfxSprite.center, pos[0], pos[1], pos[2]);
          gl.uniform1f(this.uVfxSprite.size, clampSz);
          gl.uniform2f(this.uVfxSprite.scale, scX, scY);
          gl.uniform1f(this.uVfxSprite.rot, rot);
          gl.uniform2f(this.uVfxSprite.grid, gCols, gRows);
          gl.uniform1f(this.uVfxSprite.frame, frameF);
          gl.uniform3f(this.uVfxSprite.color, rgb[0], rgb[1], rgb[2]);
          gl.uniform1f(this.uVfxSprite.alpha, Math.max(0.0, Math.min(0.95, alpha)));
          gl.drawArrays(gl.TRIANGLES, 0, 6);
        };
        const emitParticles = (origin, baseSeed, count, ageF, lifeF, modeKind, rad, rgb, rgb2, layers, fallbackTex, fallbackGrid, fallbackAdd, velDir = null) => {
          const lay0 = (layers && layers[0]) ? layers[0] : [fallbackTex || "", fallbackGrid[0] || 1, fallbackGrid[1] || 1, fallbackGrid[2] || 1, fallbackAdd ? 1 : 0];
          const lay1 = (layers && layers[1]) ? layers[1] : lay0;
          const ageN = Math.max(0, Math.min(1, ageF / Math.max(1, lifeF)));
          for (let pi = 0; pi < count; pi++) {
            const l = (pi % 3 === 2) ? lay1 : lay0;
            const h1 = this._vfxHash(baseSeed + pi * 17.3);
            const h2 = this._vfxHash(baseSeed + pi * 31.7);
            const h3 = this._vfxHash(baseSeed + pi * 53.1);
            const localPhase = ((ageF * 0.045 + h1) % 1.0);
            const pFade = Math.sin(localPhase * Math.PI) * (1.0 - ageN * 0.65);
            if (pFade <= 0.04) continue;
            const ang = h2 * Math.PI * 2 + ageF * (0.04 + h3 * 0.03);
            let px = origin[0], py = origin[1], pz = origin[2];
            let sx = 1.0, sy = 1.0, rot = ang + h3 * 3.14;
            let psz = 0.14 + h3 * 0.14;
            if (modeKind === "pillar") {
              const rr = (0.12 + h1 * 0.85) * Math.min(rad, 1.4);
              px += Math.cos(ang) * rr;
              pz += Math.sin(ang) * rr;
              py = Math.max(0.06, 0.15 + localPhase * (2.6 + h3 * 2.2));
              sx = 0.55; sy = 1.55; rot = 0;
              psz = 0.12 + h3 * 0.14;
            } else if (modeKind === "aoe") {
              const rr = (0.25 + localPhase * 0.90) * Math.min(rad, 3.2);
              px += Math.cos(ang) * rr;
              pz += Math.sin(ang) * rr;
              py = 0.10 + localPhase * (0.35 + h3 * 0.95);
              psz = 0.14 + h3 * 0.18;
            } else if (modeKind === "burst") {
              const distB = (0.12 + ageN * 1.15) * Math.min(1.4, Math.max(0.5, rad)) * (0.5 + h1);
              const elev = (h2 - 0.35) * 1.6;
              px += Math.cos(ang) * distB;
              pz += Math.sin(ang) * distB;
              py = Math.max(0.08, origin[1] + Math.sin(elev) * distB);
              sx = 0.72; sy = 1.35;
              psz = 0.10 + h3 * 0.12;
            } else if (modeKind === "blade") {
              const jit = (h1 - 0.5) * 0.24;
              px += Math.cos(ang) * 0.14 + jit * 0.4;
              pz += Math.sin(ang) * 0.14;
              py += 0.06 + localPhase * 0.32 + (h2 - 0.5) * 0.14;
              psz = 0.07 + h3 * 0.08;
            } else {
              const bd = velDir || [0, 0, -1];
              const back = (0.12 + localPhase * 0.85) * (0.6 + h1);
              px -= bd[0] * back + Math.cos(ang) * 0.14;
              py -= bd[1] * back + (h3 - 0.4) * 0.18;
              pz -= bd[2] * back + Math.sin(ang) * 0.14;
              psz = 0.09 + h3 * 0.12;
            }
            const colMix = [
              rgb[0] + (rgb2[0] - rgb[0]) * localPhase,
              rgb[1] + (rgb2[1] - rgb[1]) * localPhase,
              rgb[2] + (rgb2[2] - rgb[2]) * localPhase,
            ];
            const nFrames = Math.max(1, Number(l[3] || 1));
            const frIdx = Math.floor(((ageF * 0.55 + h1 * nFrames) % nFrames));
            drawSprite(
              [px, py, pz], psz, sx, sy, rot,
              l[0] || "", [l[1] || 1, l[2] || 1], frIdx,
              colMix, 0.72 * pFade, l[4] !== undefined ? Boolean(l[4]) : true
            );
          }
        };

        // 4a. Shape-matched Bullet VFX (FLVER mesh / Vertical Pillar / Ground Shockwave / Streak + Flipbook Particles)
        const nonAtlasTex = (stem, grid) => (grid && (grid[0] > 1 || grid[1] > 1)) ? null : stem;
        for (const ab of bulletVfxItems) {
          const lifeF = Math.max(4, ab.lifeF || 30);
          const ageN = Math.max(0, Math.min(1, ab.ageF / lifeF));
          const fade = Math.max(0.14, 1.0 - Math.max(0, ageN - 0.70) / 0.30);
          const vm = ab.meshStem ? this.vfxMeshes.get(ab.meshStem) : null;
          spriteBound = false;
          if (ab.isPillar) {
            const pRad = ab.noDmg ? 0.18 : Math.max(0.24, Math.min(0.68, ab.r * 0.28));
            const pH = ab.noDmg ? 4.4 : 5.4;
            const pMat = new Float32Array([
              pRad, 0, 0, 0,
              0, pH, 0, 0,
              0, 0, pRad, 0,
              ab.pos[0], 0.04, ab.pos[2], 1,
            ]);
            if (this.vfxPillarMesh) {
              drawMeshObj(
                this.vfxPillarMesh.vao, this.vfxPillarMesh.count, this.vfxPillarMesh.idxType,
                pMat, nonAtlasTex(ab.texStem, ab.grid), ab.rgb, ab.rgb2 || ab.rgb,
                (ab.noDmg ? 0.24 : 0.42) * fade, [0, -ab.ageF * 0.05], 1.0, true
              );
            }
            if (!ab.noDmg && this.vfxRingMesh) {
              const rRad = Math.max(0.45, Math.min(2.6, ab.r * (0.55 + 0.55 * ageN)));
              const rMat = new Float32Array([rRad, 0, 0, 0, 0, 1, 0, 0, 0, 0, rRad, 0, ab.pos[0], 0.08, ab.pos[2], 1]);
              drawMeshObj(
                this.vfxRingMesh.vao, this.vfxRingMesh.count, this.vfxRingMesh.idxType,
                rMat, nonAtlasTex(ab.texStem, ab.grid), ab.rgb, ab.rgb2 || ab.rgb,
                0.46 * fade, [ab.ageF * 0.02, -ageN * 0.5], 2.0, true
              );
            }
            emitParticles(ab.pos, ab.seed || 11, ab.noDmg ? 8 : 16, ab.ageF, lifeF, "pillar", pRad, ab.rgb, ab.rgb2 || ab.rgb, ab.layers, ab.texStem, ab.grid, ab.isAdditive);
          } else if (vm) {
            if (vm.isShell) {
              const grow = 0.30 + 0.70 * Math.pow(ageN, 0.65);
              const sc = Math.max(0.28, ab.r * 1.65 * grow) / Math.max(0.15, vm.maxExt || 1.0);
              const modM = m4BasisForward(ab.pos, ab.dir, sc);
              gl.enable(gl.CULL_FACE);
              drawMeshObj(
                vm.vao, vm.count, vm.idxType,
                modM, null, ab.rgb, ab.rgb2 || ab.rgb,
                0.44 * fade, [0, -ab.ageF * 0.04], 4.0, true
              );
            } else {
              const sc = Math.max(0.28, ab.r * 1.85) / Math.max(0.15, vm.maxExt || 1.0);
              const modM = m4BasisForward(ab.pos, ab.dir, sc);
              drawMeshObj(
                vm.vao, vm.count, vm.idxType,
                modM, nonAtlasTex(ab.texStem, ab.grid), ab.rgb, ab.rgb2 || ab.rgb,
                0.62 * fade, [0, -ab.ageF * 0.03], 0.0, ab.isAdditive
              );
            }
            emitParticles(ab.pos, ab.seed || 17, 12, ab.ageF, lifeF, Math.abs(ab.v0 || 0) < 0.25 ? "aoe" : "proj", ab.r, ab.rgb, ab.rgb2 || ab.rgb, ab.layers, ab.texStem, ab.grid, ab.isAdditive, ab.dir);
          } else if (ab.isGroundAoe) {
            if (this.vfxRingMesh) {
              const rRad = Math.max(0.5, ab.r * (0.50 + 0.58 * ageN));
              const rMat = new Float32Array([rRad, 0, 0, 0, 0, 1, 0, 0, 0, 0, rRad, 0, ab.pos[0], 0.08, ab.pos[2], 1]);
              drawMeshObj(
                this.vfxRingMesh.vao, this.vfxRingMesh.count, this.vfxRingMesh.idxType,
                rMat, nonAtlasTex(ab.texStem, ab.grid), ab.rgb, ab.rgb2 || ab.rgb,
                0.58 * fade, [ab.ageF * 0.02, -ageN * 0.4], 2.0, ab.isAdditive
              );
            }
            emitParticles(ab.pos, ab.seed || 23, 16, ab.ageF, lifeF, "aoe", ab.r, ab.rgb, ab.rgb2 || ab.rgb, ab.layers, ab.texStem, ab.grid, ab.isAdditive);
          } else {
            const angYaw = Math.atan2(ab.dir[0], ab.dir[2]);
            const fr = Math.floor((ab.ageF * 0.6) % Math.max(1, (ab.grid && ab.grid[2]) || 1));
            drawSprite(
              ab.pos, Math.min(0.28, Math.max(0.14, ab.r * 0.65)), 0.45, 1.35, -angYaw,
              ab.texStem, ab.grid || [1, 1], fr, ab.rgb, 0.85 * fade, ab.isAdditive
            );
            emitParticles(ab.pos, ab.seed || 31, 10, ab.ageF, lifeF, "proj", ab.r, ab.rgb, ab.rgb2 || ab.rgb, ab.layers, ab.texStem, ab.grid, ab.isAdditive, ab.dir);
          }
        }

        // 4b. Skill TAE VFX (Swept Weapon Ribbons, Blade Aura, & Skill Particles)
        if (moveVfxActive.length) {
          const histSteps = 5;
          const histSegsR = [];
          const histSegsL = [];
          let tipDistR = 0, tipDistL = 0;
          if (this.skeleton && this.clip && this._scanTmpWorld.length && moveVfxActive.some((m) => m.isWep)) {
            const segLoc = this._getWeaponSegmentLocal();
            for (let si = histSteps - 1; si >= 0; si--) {
              const tf = Math.max(0, this.t60 - si * 1.4);
              this._evaluateClipInto(this.clip, tf, null, this._scanTmpWorld);
              const hyaw = this._getPlayerYawRad(tf);
              const hpRot = hyaw !== 0 ? m4RotateY(hyaw) : null;
              const hatts = this._getWeaponAttachMatrices(hpRot, this._scanTmpWorld);
              if (hatts[0]) {
                histSegsR.push([transformPt(hatts[0].glMat, segLoc[0]), transformPt(hatts[0].glMat, segLoc[1])]);
              }
              const lAtt = hatts.find((a) => a.isLeft);
              if (lAtt) {
                histSegsL.push([transformPt(lAtt.glMat, segLoc[0]), transformPt(lAtt.glMat, segLoc[1])]);
              }
            }
            for (let k = 1; k < histSegsR.length; k++) {
              const a = histSegsR[k - 1][1], b = histSegsR[k][1];
              tipDistR += Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
            }
            for (let k = 1; k < histSegsL.length; k++) {
              const a = histSegsL[k - 1][1], b = histSegsL[k][1];
              tipDistL += Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
            }
          }

          for (const mvx of moveVfxActive) {
            spriteBound = false;
            const fade = Math.max(0.18, 1.0 - Math.max(0, (mvx.ageF / Math.max(1, mvx.lifeF)) - 0.72) / 0.28);
            const vm = mvx.meshStem ? this.vfxMeshes.get(mvx.meshStem) : null;
            if (mvx.isWep) {
              const hSegs = (mvx.wantsLeft && histSegsL.length >= 2) ? histSegsL : histSegsR;
              const tipDist = (mvx.wantsLeft && histSegsL.length >= 2) ? tipDistL : tipDistR;
              if (this.vfxRibbonVao && this.vfxMeshProg && hSegs.length >= 2) {
                const verts = [];
                let useCols = 0;
                if (tipDist >= 0.22) {
                  for (let k = 0; k < hSegs.length; k++) {
                    const u = k / (hSegs.length - 1);
                    const pA = hSegs[k][0], pB = hSegs[k][1];
                    verts.push(pA[0], pA[1], pA[2], u, 0.0);
                    verts.push(pB[0], pB[1], pB[2], u, 1.0);
                    useCols++;
                  }
                } else {
                  const pA = hSegs[hSegs.length - 1][0], pB = hSegs[hSegs.length - 1][1];
                  const off = [camRight[0] * 0.045, camRight[1] * 0.045, camRight[2] * 0.045];
                  verts.push(pA[0] - off[0], pA[1] - off[1], pA[2] - off[2], 0.5, 0.0);
                  verts.push(pB[0] - off[0], pB[1] - off[1], pB[2] - off[2], 0.5, 1.0);
                  verts.push(pA[0] + off[0], pA[1] + off[1], pA[2] + off[2], 0.5, 0.0);
                  verts.push(pB[0] + off[0], pB[1] + off[1], pB[2] + off[2], 0.5, 1.0);
                  useCols = 2;
                }
                if (useCols >= 2) {
                  spriteBound = false;
                  setBlend(mvx.isAdditive);
                  gl.disable(gl.CULL_FACE);
                  gl.useProgram(this.vfxMeshProg);
                  gl.uniformMatrix4fv(this.uVfxMesh.viewProj, false, viewProj);
                  gl.uniformMatrix4fv(this.uVfxMesh.model, false, m4Identity());
                  gl.uniform1i(this.uVfxMesh.tex, 0);
                  bindVfxTex(nonAtlasTex(mvx.texStem, mvx.grid), this.uVfxMesh);
                  gl.uniform3f(this.uVfxMesh.color, mvx.rgb[0], mvx.rgb[1], mvx.rgb[2]);
                  const r2 = mvx.rgb2 || mvx.rgb;
                  gl.uniform3f(this.uVfxMesh.color2, r2[0], r2[1], r2[2]);
                  gl.uniform2f(this.uVfxMesh.uvScroll, -mvx.ageF * 0.03, 0);
                  gl.uniform1f(this.uVfxMesh.shapeMode, 3.0);
                  gl.uniform1f(this.uVfxMesh.alpha, (tipDist >= 0.22 ? 0.62 : 0.42) * fade);
                  gl.uniform3f(this.uVfxMesh.camPos, eye[0], eye[1], eye[2]);
                  gl.bindVertexArray(this.vfxRibbonVao);
                  gl.bindBuffer(gl.ARRAY_BUFFER, this.vfxRibbonVbo);
                  gl.bufferSubData(gl.ARRAY_BUFFER, 0, new Float32Array(verts));
                  gl.drawArrays(gl.TRIANGLE_STRIP, 0, useCols * 2);
                  gl.enable(gl.CULL_FACE);
                }
              }
              emitParticles(mvx.pos, mvx.seed || 41, tipDist >= 0.22 ? 10 : 7, mvx.ageF, mvx.lifeF, "blade", 0.35, mvx.rgb, mvx.rgb2 || mvx.rgb, mvx.layers, mvx.texStem, mvx.grid, mvx.isAdditive);
            } else if (vm) {
              if (vm.isShell) {
                const mAgeN = Math.max(0, Math.min(1, mvx.ageF / Math.max(1, mvx.lifeF)));
                const grow = 0.32 + 0.88 * Math.pow(mAgeN, 0.60);
                const sc = (1.35 * grow) / Math.max(0.15, vm.maxExt || 1.0);
                const modM = m4BasisForward(mvx.pos, mvx.dir, sc);
                gl.enable(gl.CULL_FACE);
                drawMeshObj(
                  vm.vao, vm.count, vm.idxType,
                  modM, null, mvx.rgb, mvx.rgb2 || mvx.rgb,
                  0.38 * fade, [0, -mvx.ageF * 0.04], 4.0, true
                );
              } else {
                const sc = 1.10 / Math.max(0.15, vm.maxExt || 1.0);
                const modM = m4BasisForward(mvx.pos, mvx.dir, sc);
                drawMeshObj(
                  vm.vao, vm.count, vm.idxType,
                  modM, nonAtlasTex(mvx.texStem, mvx.grid), mvx.rgb, mvx.rgb2 || mvx.rgb,
                  0.62 * fade, [0, -mvx.ageF * 0.02], 0.0, mvx.isAdditive
                );
              }
              emitParticles(mvx.pos, mvx.seed || 47, 8, mvx.ageF, mvx.lifeF, "aoe", 0.9, mvx.rgb, mvx.rgb2 || mvx.rgb, mvx.layers, mvx.texStem, mvx.grid, mvx.isAdditive);
            } else {
              emitParticles(mvx.pos, mvx.seed || 53, 12, mvx.ageF, mvx.lifeF, "aoe", 0.85, mvx.rgb, mvx.rgb2 || mvx.rgb, mvx.layers, mvx.texStem, mvx.grid, mvx.isAdditive);
            }
          }
        }

        // 4c. Radial Particle Impact Bursts
        for (const br of bSim.impactBursts) {
          emitParticles(
            br.pos, br.seed || 61, 10, br.ageF, 16.0, "burst", br.r,
            br.rgb, br.rgb2 || br.rgb, br.layers, br.texStem, br.grid || [1, 1, 1],
            br.isAdditive !== undefined ? br.isAdditive : true
          );
        }

        gl.bindVertexArray(null);
        gl.depthMask(true);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      }
    }

    getStatus() {
      return {
        webglReady: Boolean(this.gl),
        error: this.error,
        boneCount: this.skeleton ? this.skeleton.bones.length : 0,
        hasClip: Boolean(this.clip),
        charParts: this.charGpuParts.length,
        enemyParts: this.enemyGpuParts.length,
        hasWeaponMesh: this.wepGpuParts.length > 0,
        reactionClipCount: Object.keys(this.reactionClips || {}).length,
      };
    }
  }

  const CombatAudio = (() => {
    let ctx = null;
    let compressor = null;
    let masterGain = null;
    let masterVolume = 0.50;
    let noiseBuf = null;
    const bufferCache = new Map();
    const failedKeys = new Set();
    const inFlight = new Set();
    const activeSources = new Set();
    let hasGameFiles = null;
    const LIGHT_WTS = new Set([
      "Dagger", "Straight Sword", "Thrusting Sword", "Curved Sword", "Katana",
      "Claw", "Fist", "Whip", "Light Greatsword", "Backhand Blade", "Perfume Bottle",
    ]);
    const HEAVY_WTS = new Set([
      "Colossal Sword", "Colossal Weapon", "Greataxe", "Great Hammer",
    ]);

    function dataUriToArrayBuffer(uri) {
      const idx = uri.indexOf(",");
      const b64 = idx >= 0 ? uri.slice(idx + 1) : uri;
      const bin = atob(b64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return bytes.buffer;
    }

    function ensureCtx() {
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        if (!ctx) ctx = new AC();
        if (!masterGain && ctx) {
          masterGain = ctx.createGain();
          masterGain.gain.value = masterVolume;
          masterGain.connect(ctx.destination);
        }
        if (!compressor && ctx && masterGain) {
          if (typeof ctx.createDynamicsCompressor === "function") {
            compressor = ctx.createDynamicsCompressor();
            compressor.threshold.value = -14;
            compressor.knee.value = 12;
            compressor.ratio.value = 8;
            compressor.attack.value = 0.003;
            compressor.release.value = 0.14;
            compressor.connect(masterGain);
          }
        }
        if (ctx.state === "suspended") ctx.resume().catch(() => {});
        if (!noiseBuf && ctx) {
          const len = Math.floor(ctx.sampleRate * 1.2);
          noiseBuf = ctx.createBuffer(1, len, ctx.sampleRate);
          const ch = noiseBuf.getChannelData(0);
          let b0 = 0, b1 = 0, b2 = 0;
          for (let i = 0; i < len; i++) {
            const w = Math.random() * 2 - 1;
            b0 = 0.997 * b0 + w * 0.029;
            b1 = 0.985 * b1 + w * 0.032;
            b2 = 0.950 * b2 + w * 0.048;
            ch[i] = Math.max(-1, Math.min(1, (b0 + b1 + b2 + w * 0.25) * 1.6));
          }
        }
        return ctx;
      } catch (_) {
        return null;
      }
    }

    function getOutNode(c) {
      return compressor || masterGain || c.destination;
    }

    function computeNormGain(buf) {
      try {
        const nCh = buf.numberOfChannels || 1;
        let peak = 0;
        let sumSq = 0;
        let actN = 0;
        for (let ci = 0; ci < nCh; ci++) {
          const data = buf.getChannelData(ci);
          for (let i = 0; i < data.length; i += 2) {
            const a = Math.abs(data[i]);
            if (a > peak) peak = a;
            if (a > 0.005) {
              sumSq += a * a;
              actN++;
            }
          }
        }
        const rms = actN > 0 ? Math.sqrt(sumSq / actN) : 0.05;
        let g = Math.min(1.35, Math.max(0.16, 0.13 / Math.max(0.015, rms)));
        if (peak * g > 0.85 && peak > 0.02) {
          g = 0.85 / peak;
        }
        return Math.max(0.12, Math.min(1.35, g));
      } catch (_) {
        return 1.0;
      }
    }

    function trackSource(src) {
      if (!src) return;
      activeSources.add(src);
      src.onended = () => activeSources.delete(src);
    }

    function stopAll() {
      for (const src of Array.from(activeSources)) {
        try { src.stop(0); } catch (_) {}
      }
      activeSources.clear();
    }

    function setVolume(vol) {
      const v = Math.max(0, Math.min(1, Number.isFinite(Number(vol)) ? Number(vol) : 0.50));
      masterVolume = v;
      if (ctx && masterGain) {
        try {
          masterGain.gain.setTargetAtTime(v, ctx.currentTime, 0.015);
        } catch (_) {
          masterGain.gain.value = v;
        }
      }
    }

    function getVolume() {
      return masterVolume;
    }

    function weightClass(wtName) {
      if (LIGHT_WTS.has(wtName)) return "light";
      if (HEAVY_WTS.has(wtName)) return "heavy";
      return "medium";
    }

    function resolveHitEventName(atkType = 0, atkMtrl = 255, wepAtkMtrl = 0, dmgLv = 1, atkAttr = 0) {
      const at = Number(atkType);
      let tKey = "cut";
      if (at === 3) {
        const aa = Number(atkAttr);
        tKey = aa === 1 ? "blow" : (aa === 2 ? "pierce" : "cut");
      } else {
        tKey = at === 1 ? "blow" : (at === 2 ? "pierce" : "cut");
      }
      const am = Number(atkMtrl);
      const wm = Number(wepAtkMtrl);
      const effMtrl = (Number.isFinite(am) && am >= 0 && am <= 4) ? am : ((Number.isFinite(wm) && wm >= 0 && wm <= 4) ? wm : 0);
      const mKey = (effMtrl === 1 || effMtrl === 2) ? "wood" : (effMtrl === 3 ? "flesh" : (effMtrl === 4 ? "stone" : "iron"));
      return `Hit:${tKey}:${mKey}:flesh`;
    }

    async function preloadEvents(eventNames) {
      if (hasGameFiles === false || !(window.pywebview && window.pywebview.api && window.pywebview.api.get_sweep_sfx_pack)) {
        return;
      }
      const needed = [];
      for (const raw of (eventNames || [])) {
        const ev = String(raw || "").trim();
        if (!ev || bufferCache.has(ev) || failedKeys.has(ev) || inFlight.has(ev)) continue;
        needed.push(ev);
        inFlight.add(ev);
      }
      if (!needed.length) return;
      try {
        const res = await window.pywebview.api.get_sweep_sfx_pack(needed);
        if (!res || res.hasGameFiles === false) {
          hasGameFiles = false;
          for (const k of needed) inFlight.delete(k);
          return;
        }
        hasGameFiles = true;
        const c = ensureCtx();
        const layerMetaMap = (res && res.layerMeta) || {};
        const layerMap = (res && res.layers) || {};
        const sounds = (res && res.sounds) || {};
        for (const k of needed) {
          inFlight.delete(k);
          let items = [];
          if (Array.isArray(layerMetaMap[k]) && layerMetaMap[k].length) {
            items = layerMetaMap[k];
          } else if (Array.isArray(layerMap[k]) && layerMap[k].length) {
            items = layerMap[k].map((uri) => ({ uri, gain: 1.0, rate: 1.0, lpf: 0, hpf: 0 }));
          } else if (sounds[k]) {
            items = [{ uri: sounds[k], gain: 1.0, rate: 1.0, lpf: 0, hpf: 0 }];
          }
          if (!items.length || !c) {
            if (!items.length) failedKeys.add(k);
            continue;
          }
          try {
            const layers = [];
            for (const item of items) {
              if (!item || !item.uri) continue;
              const ab = dataUriToArrayBuffer(item.uri);
              const buf = await c.decodeAudioData(ab);
              if (buf && buf.duration > 0) {
                layers.push({
                  buffer: buf,
                  normGain: computeNormGain(buf),
                  gain: Number.isFinite(Number(item.gain)) ? Number(item.gain) : 1.0,
                  rate: Number.isFinite(Number(item.rate)) ? Number(item.rate) : 1.0,
                  lpf: Number(item.lpf) || 0,
                  hpf: Number(item.hpf) || 0,
                });
              }
            }
            if (layers.length) bufferCache.set(k, layers);
            else failedKeys.add(k);
          } catch (_) {
            failedKeys.add(k);
          }
        }
      } catch (_) {
        for (const k of needed) inFlight.delete(k);
      }
    }

    function playGameEvent(eventName, speed = 1.0, volume = 1.0) {
      const ev = String(eventName || "").trim();
      const layers = bufferCache.get(ev);
      if (!layers || !layers.length) return false;
      const c = ensureCtx();
      if (!c) return false;
      try {
        const now = c.currentTime;
        const scale = Math.max(0.05, Math.min(1.5, Number(volume) || 1.0));
        const layerScale = 1.0 / Math.sqrt(Math.max(1, layers.length));
        const out = getOutNode(c);
        for (const layer of layers) {
          const src = c.createBufferSource();
          src.buffer = layer.buffer;
          src.playbackRate.value = Math.max(0.25, Math.min(4.0, layer.rate || 1.0));
          let node = src;
          if (layer.lpf > 1) {
            const lp = c.createBiquadFilter();
            lp.type = "lowpass";
            lp.frequency.value = Math.max(120, Math.min(18000, 20000 * Math.pow(0.001, layer.lpf / 100.0)));
            node.connect(lp);
            node = lp;
          }
          if (layer.hpf > 1) {
            const hp = c.createBiquadFilter();
            hp.type = "highpass";
            hp.frequency.value = Math.max(25, Math.min(12000, 20 * Math.pow(1000, layer.hpf / 100.0)));
            node.connect(hp);
            node = hp;
          }
          const g = c.createGain();
          g.gain.value = Math.max(0.005, Math.min(0.80, (layer.gain ?? 1.0) * (layer.normGain ?? 1.0) * scale * layerScale));
          node.connect(g).connect(out);
          trackSource(src);
          src.start(now);
        }
        return true;
      } catch (_) {
        return false;
      }
    }

    return {
      unlock() {
        ensureCtx();
      },
      setVolume,
      getVolume,
      stopAll,
      getNormStats() {
        const stats = {};
        for (const [k, ls] of bufferCache.entries()) {
          stats[k] = ls.map((l) => l.normGain);
        }
        return { hasCompressor: Boolean(compressor), cached: stats };
      },
      preloadEvents,
      playGameEvent,
      resolveHitEventName,
      hasDecodedEvent(ev) {
        return bufferCache.has(String(ev || "").trim());
      },
      playWindup(isCharged) {
        const c = ensureCtx();
        if (!c || !noiseBuf) return;
        try {
          const now = c.currentTime;
          const out = getOutNode(c);
          const dur = isCharged ? 0.22 : 0.14;
          const src = c.createBufferSource();
          src.buffer = noiseBuf;
          const bp = c.createBiquadFilter();
          bp.type = "bandpass";
          bp.frequency.setValueAtTime(520, now);
          bp.frequency.exponentialRampToValueAtTime(1180, now + dur);
          bp.Q.value = 3.2;
          const g = c.createGain();
          g.gain.setValueAtTime(0.0001, now);
          g.gain.linearRampToValueAtTime(isCharged ? 0.12 : 0.07, now + 0.04);
          g.gain.exponentialRampToValueAtTime(0.0001, now + dur);
          src.connect(bp).connect(g).connect(out);
          src.start(now, Math.random() * 0.3, dur);

          if (isCharged) {
            const osc = c.createOscillator();
            osc.type = "triangle";
            osc.frequency.setValueAtTime(920, now);
            osc.frequency.exponentialRampToValueAtTime(1420, now + 0.18);
            const og = c.createGain();
            og.gain.setValueAtTime(0.0001, now);
            og.gain.linearRampToValueAtTime(0.04, now + 0.03);
            og.gain.exponentialRampToValueAtTime(0.0001, now + 0.20);
            osc.connect(og).connect(out);
            osc.start(now);
            osc.stop(now + 0.21);
          }
        } catch (_) {}
      },
      playSwing(wtName, speed = 0.5, isHeavyMove = false, isLeft = false) {
        const c = ensureCtx();
        if (!c || !noiseBuf) return;
        try {
          const now = c.currentTime + (isLeft ? 0.035 : 0.0);
          const out = getOutNode(c);
          const wc = weightClass(wtName || "");
          const sp = Math.max(0.35, Math.min(1.25, Number(speed) || 0.5));
          const baseDur = wc === "light" ? 0.16 : (wc === "heavy" ? 0.34 : 0.23);
          const dur = (baseDur + (isHeavyMove ? 0.06 : 0.0)) / Math.pow(sp / 0.65, 0.35);

          const src = c.createBufferSource();
          src.buffer = noiseBuf;
          const bp = c.createBiquadFilter();
          bp.type = "bandpass";
          const fStart = wc === "light" ? 420 : (wc === "heavy" ? 130 : 240);
          const fPeak = (wc === "light" ? 1950 : (wc === "heavy" ? 560 : 1080)) * (isLeft ? 1.12 : 1.0);
          bp.frequency.setValueAtTime(fStart, now);
          bp.frequency.exponentialRampToValueAtTime(fPeak, now + dur * 0.38);
          bp.frequency.exponentialRampToValueAtTime(fStart * 0.85, now + dur);
          bp.Q.value = wc === "light" ? 1.4 : (wc === "heavy" ? 1.9 : 1.6);

          const g = c.createGain();
          const vol = (wc === "heavy" ? 0.36 : (wc === "light" ? 0.22 : 0.28)) * (isHeavyMove ? 1.15 : 1.0);
          g.gain.setValueAtTime(0.0001, now);
          g.gain.linearRampToValueAtTime(vol, now + dur * 0.24);
          g.gain.exponentialRampToValueAtTime(0.0001, now + dur);
          src.connect(bp).connect(g).connect(out);
          src.start(now, Math.random() * 0.4, dur + 0.02);

          // Low air displacement body for medium/heavy swings
          const osc = c.createOscillator();
          osc.type = "sine";
          const oStart = wc === "light" ? 240 : (wc === "heavy" ? 95 : 145);
          osc.frequency.setValueAtTime(oStart, now);
          osc.frequency.exponentialRampToValueAtTime(Math.max(42, oStart * 0.45), now + dur * 0.85);
          const og = c.createGain();
          og.gain.setValueAtTime(0.0001, now);
          og.gain.linearRampToValueAtTime(wc === "heavy" ? 0.16 : 0.08, now + dur * 0.22);
          og.gain.exponentialRampToValueAtTime(0.0001, now + dur * 0.9);
          osc.connect(og).connect(out);
          osc.start(now);
          osc.stop(now + dur);
        } catch (_) {}
      },
      playHit(dmgLv = 1, wtName = "", speed = 0.5) {
        const c = ensureCtx();
        if (!c || !noiseBuf) return;
        try {
          const now = c.currentTime;
          const out = getOutNode(c);
          const lv = Number(dmgLv || 1);
          const isCrush = [4, 5, 6, 7, 9, 11].includes(lv);
          const isHeavy = isCrush || [2, 3, 8].includes(lv);
          const wc = weightClass(wtName || "");

          // 1. Sub-bass body/armor thump
          const sub = c.createOscillator();
          sub.type = isCrush ? "triangle" : "sine";
          const f0 = isCrush ? 145 : (isHeavy ? 175 : 210);
          const f1 = isCrush ? 34 : (isHeavy ? 44 : 62);
          const punchDur = isCrush ? 0.28 : (isHeavy ? 0.20 : 0.13);
          sub.frequency.setValueAtTime(f0, now);
          sub.frequency.exponentialRampToValueAtTime(f1, now + punchDur);
          const sg = c.createGain();
          sg.gain.setValueAtTime(0.0001, now);
          sg.gain.linearRampToValueAtTime(isCrush ? 0.38 : (isHeavy ? 0.28 : 0.20), now + 0.008);
          sg.gain.exponentialRampToValueAtTime(0.0001, now + punchDur);
          sub.connect(sg).connect(out);
          sub.start(now);
          sub.stop(now + punchDur + 0.02);

          // 2. Crunch / cleave filtered burst
          const cDur = isCrush ? 0.22 : (isHeavy ? 0.15 : 0.10);
          const src = c.createBufferSource();
          src.buffer = noiseBuf;
          const lp = c.createBiquadFilter();
          lp.type = "bandpass";
          lp.frequency.setValueAtTime(wc === "light" ? 2100 : (wc === "heavy" ? 950 : 1450), now);
          lp.frequency.exponentialRampToValueAtTime(280, now + cDur);
          lp.Q.value = 1.1;
          const cg = c.createGain();
          cg.gain.setValueAtTime(0.0001, now);
          cg.gain.linearRampToValueAtTime(isCrush ? 0.30 : (isHeavy ? 0.24 : 0.18), now + 0.006);
          cg.gain.exponentialRampToValueAtTime(0.0001, now + cDur);
          src.connect(lp).connect(cg).connect(out);
          src.start(now, Math.random() * 0.4, cDur + 0.02);

          // 3. Subtle chainmail/steel impact ping on medium+ hits
          if (isHeavy || wc !== "light") {
            const ping = c.createOscillator();
            ping.type = "sine";
            ping.frequency.setValueAtTime(isCrush ? 680 : 1040, now);
            ping.frequency.exponentialRampToValueAtTime(isCrush ? 390 : 720, now + 0.16);
            const pg = c.createGain();
            pg.gain.setValueAtTime(0.0001, now);
            pg.gain.linearRampToValueAtTime(isCrush ? 0.09 : 0.06, now + 0.005);
            pg.gain.exponentialRampToValueAtTime(0.0001, now + 0.18);
            ping.connect(pg).connect(out);
            ping.start(now);
            ping.stop(now + 0.19);
          }
        } catch (_) {}
      },
    };
  })();

  window.ErrSweepsAudio = CombatAudio;

  window.ErrSweeps3D = {
    create(canvas) {
      return new Sweeps3DRenderer(canvas);
    },
  };
})();
