"use client";
import { useEffect, useRef } from "react";
import * as THREE from "three";

/**
 * Light-theme "signal field" backdrop for the JobFlow-style hero (three r186).
 * Job signals drift toward one bright match-beacon (signals -> Match -> JobFlow),
 * over a calm indigo lattice. Canvas only — content overlays via CSS.
 * Reduced-motion AND weak devices (small screen / save-data) get one static frame.
 * Opacity kept low so ink text stays readable. Fully disposed on unmount.
 */
export function HeroBackdrop() {
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const weak =
      window.matchMedia("(max-width: 768px)").matches ||
      Boolean((navigator as any).connection?.saveData);
    const staticFrame = reduce || weak;

    const renderer = new THREE.WebGLRenderer({ antialias: !weak, alpha: true });
    renderer.setPixelRatio(weak ? 1 : Math.min(window.devicePixelRatio, 2));
    renderer.setSize(el.clientWidth, el.clientHeight);
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(60, el.clientWidth / el.clientHeight, 0.1, 100);
    camera.position.set(0, 2.4, 7.5);

    // --- indigo wave lattice --------------------------------------------------
    const COLS = weak ? 48 : 95, ROWS = weak ? 24 : 42;
    const count = COLS * ROWS;
    const base = new Float32Array(count * 2);
    const posArr = new Float32Array(count * 3);
    let k = 0;
    for (let r = 0; r < ROWS; r++) {
      for (let c = 0; c < COLS; c++) {
        const x = (c / (COLS - 1) - 0.5) * 18;
        const y = (r / (ROWS - 1) - 0.5) * 10;
        base[k * 2] = x;
        base[k * 2 + 1] = y;
        posArr[k * 3] = x;
        posArr[k * 3 + 1] = y;
        posArr[k * 3 + 2] = 0;
        k++;
      }
    }
    const waveGeo = new THREE.BufferGeometry();
    waveGeo.setAttribute("position", new THREE.BufferAttribute(posArr, 3));
    const waveMat = new THREE.PointsMaterial({
      color: 0x6366f1, size: 0.05, transparent: true, opacity: 0.34, depthWrite: false,
    });
    const wave = new THREE.Points(waveGeo, waveMat);
    wave.rotation.x = -0.5;
    scene.add(wave);

    const waveAt = (x: number, y: number, t: number) =>
      Math.sin(x * 0.5 + t * 0.8) * 0.55 + Math.cos(y * 0.65 + t * 0.6) * 0.45;

    // --- emerald hit-sparks drift toward the match-beacon ------------------------
    // Narrative: scattered job signals converge on the one selected opportunity.
    const BEACON = { x: 4.6, y: 0.6 };
    const HN = weak ? 26 : 70;
    const hitPos = new Float32Array(HN * 3);
    const hitPhase = new Float32Array(HN);
    for (let i = 0; i < HN; i++) {
      hitPos[i * 3] = (Math.random() - 0.5) * 14;
      hitPos[i * 3 + 1] = (Math.random() - 0.5) * 7.5;
      hitPos[i * 3 + 2] = Math.random() * 1.1;
      hitPhase[i] = Math.random() * Math.PI * 2;
    }
    const hitGeo = new THREE.BufferGeometry();
    hitGeo.setAttribute("position", new THREE.BufferAttribute(hitPos, 3));
    const hitMat = new THREE.PointsMaterial({
      color: 0x10b981, size: 0.1, transparent: true, opacity: 0.55, depthWrite: false,
    });
    const hits = new THREE.Points(hitGeo, hitMat);
    hits.rotation.x = -0.5;
    scene.add(hits);

    // The beacon itself: a tight bright cluster marking the match.
    const BN = 14;
    const beaconPos = new Float32Array(BN * 3);
    for (let i = 0; i < BN; i++) {
      beaconPos[i * 3] = BEACON.x + (Math.random() - 0.5) * 0.9;
      beaconPos[i * 3 + 1] = BEACON.y + (Math.random() - 0.5) * 0.9;
      beaconPos[i * 3 + 2] = 0.4 + Math.random() * 0.5;
    }
    const beaconGeo = new THREE.BufferGeometry();
    beaconGeo.setAttribute("position", new THREE.BufferAttribute(beaconPos, 3));
    const beaconMat = new THREE.PointsMaterial({
      color: 0x4f46e5, size: 0.16, transparent: true, opacity: 0.9, depthWrite: false,
    });
    const beacon = new THREE.Points(beaconGeo, beaconMat);
    beacon.rotation.x = -0.5;
    scene.add(beacon);

    // --- interaction ------------------------------------------------------------
    let mx = 0, my = 0;
    const onMouse = (e: MouseEvent) => {
      mx = e.clientX / window.innerWidth - 0.5;
      my = e.clientY / window.innerHeight - 0.5;
    };
    window.addEventListener("mousemove", onMouse);

    const renderFrame = (t: number) => {
      const wp = waveGeo.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i < count; i++) {
        wp.setZ(i, waveAt(base[i * 2], base[i * 2 + 1], t));
      }
      wp.needsUpdate = true;
      const hp = hitGeo.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i < HN; i++) {
        // drift toward the beacon; recycle at the edge once arrived
        const hx = hp.getX(i), hy = hp.getY(i);
        const dx = BEACON.x - hx, dy = BEACON.y - hy;
        const dist = Math.hypot(dx, dy);
        if (dist < 0.5) {
          hp.setX(i, (Math.random() - 0.5) * 14);
          hp.setY(i, (Math.random() - 0.5) * 7.5);
        } else {
          hp.setX(i, hx + (dx / dist) * 0.02);
          hp.setY(i, hy + (dy / dist) * 0.02 + Math.sin(t * 1.6 + hitPhase[i]) * 0.0022);
        }
      }
      hp.needsUpdate = true;
      beaconMat.opacity = 0.65 + Math.sin(t * 2.2) * 0.25; // beacon breathes
      camera.position.x += (mx * 1.3 - camera.position.x) * 0.045;
      camera.position.y += (2.4 - my * 1.0 - camera.position.y) * 0.045;
      camera.lookAt(0, 0, 0);
      const fade = Math.max(0, 1 - window.scrollY / (el.clientHeight * 1.2));
      renderer.domElement.style.opacity = String(0.35 + 0.65 * fade);
      renderer.render(scene, camera);
    };

    let raf = 0;
    const onResize = () => {
      camera.aspect = el.clientWidth / el.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(el.clientWidth, el.clientHeight);
      if (staticFrame) renderFrame(1.4);
    };
    window.addEventListener("resize", onResize);

    if (staticFrame) {
      renderFrame(1.4);
    } else {
      const clock = new THREE.Clock();
      const tick = () => {
        renderFrame(clock.getElapsedTime());
        raf = requestAnimationFrame(tick);
      };
      tick();
    }

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("mousemove", onMouse);
      window.removeEventListener("resize", onResize);
      scene.remove(wave, hits, beacon);
      waveGeo.dispose();
      waveMat.dispose();
      hitGeo.dispose();
      hitMat.dispose();
      beaconGeo.dispose();
      beaconMat.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  return <div className="hero-bg" ref={host} aria-hidden />;
}
