"use client";

import { useEffect, useRef } from "react";

import { useAppearance } from "@/lib/appearance";
import type { Appearance } from "@/lib/appearance-script";
import { createEarth, findOnPage, findSun, wrap, type Place, type View } from "@/lib/earth";

/** How far the globe turns by itself, in degrees per second. Once around takes four minutes. */
const SPEED = 1.5;

type EarthProps = {
  /** The screen in front of it. globals.css says where the globe is on each one. */
  screen: "sign-in" | "start" | "chat" | "usage";
  /** The place to turn to first. Without one, this is the part of the world where the user is. */
  pin?: Place & { label: string };
};

type Goal = EarthProps & { appearance?: Appearance };

/** The slowly turning Earth behind the page, with the daylight it has right now, and the stars. */
export function Earth({ screen, pin }: EarthProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const discRef = useRef<HTMLDivElement>(null);
  const pinRef = useRef<HTMLParagraphElement>(null);
  const appearance = useAppearance();
  const goalRef = useRef<Goal>({ screen, pin });
  const wakeRef = useRef(() => {});

  useEffect(() => {
    goalRef.current = { screen, pin, appearance };
    wakeRef.current();
  }, [screen, pin, appearance]);

  useEffect(() => {
    const { wake, stop } = startEarth(canvasRef.current!, discRef.current!, pinRef.current!, () => goalRef.current);
    wakeRef.current = wake;
    return stop;
  }, []);

  return (
    <div className="earth" data-screen={screen} aria-hidden="true">
      <canvas ref={canvasRef} />
      {/* It is empty. Its place and size on the page are those of the globe. */}
      <div ref={discRef} className="earth-disc" />
      <p ref={pinRef} className="pin" hidden={!pin}>
        {pin?.label}
      </p>
    </div>
  );
}

/** Move a value towards its goal, quickly at first and then ever more slowly. */
function approach(value: number, goal: number, seconds: number, slowness: number) {
  return goal + (value - goal) * Math.exp(-seconds / slowness);
}

function startEarth(
  canvas: HTMLCanvasElement,
  disc: HTMLElement,
  pinLabel: HTMLElement,
  getGoal: () => Goal,
) {
  const noMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const darkSystem = window.matchMedia("(prefers-color-scheme: dark)");
  const stopping = new AbortController();
  const { signal } = stopping;

  /** Roughly where the user is. The time zone gives away how far east, but not how far north. */
  const home: Place = { latitude: 23, longitude: -new Date().getTimezoneOffset() / 4 };

  let earth: Awaited<ReturnType<typeof createEarth>>;
  let center: Place | undefined;
  /** The place it turned to last, and how many degrees it has gone on from there. */
  let place: Place = home;
  let turned = 0;
  /** For how many seconds the stars have been moving. */
  let clock = 0;
  let request = 0;
  let previousTime = 0;
  let firstTime = 0;
  /** Until then, the page moves the globe or fades it out. */
  let movesUntil = 0;

  function animate() {
    if (request || !earth) return;
    previousTime = performance.now();
    request = requestAnimationFrame(drawFrame);
  }

  function drawFrame(time: number) {
    request = 0;
    const { screen, pin, appearance } = getGoal();
    const { left, top, width } = disc.getBoundingClientRect();
    const isMoving = time < movesUntil;
    const isHidden = screen === "chat" || screen === "usage";
    if (!earth || (isHidden && !isMoving)) return;

    firstTime ||= time;
    const start = noMotion.matches ? 1 : Math.min((time - firstTime) / 3000, 1);
    // The slow turning looks smooth with 30 to 40 pictures per second, which saves power.
    if (start === 1 && !isMoving && time - previousTime < 24) {
      request = requestAnimationFrame(drawFrame);
      return;
    }
    const seconds = Math.min((time - previousTime) / 1000, 0.1);
    previousTime = time;

    if (place !== (pin ?? home)) {
      place = pin ?? home;
      turned = 0;
    }
    if (!noMotion.matches) {
      turned += seconds * SPEED;
      clock += seconds;
    }
    const rise = Number(getComputedStyle(disc).getPropertyValue("--rise"));
    const goal: Place = { latitude: place.latitude - rise, longitude: place.longitude - turned };
    if (!center || noMotion.matches) {
      center = goal;
    } else {
      // Turn whichever way is shorter.
      goal.longitude = center.longitude + wrap(goal.longitude - center.longitude);
      center = {
        latitude: approach(center.latitude, goal.latitude, seconds, 0.6),
        longitude: approach(center.longitude, goal.longitude, seconds, 0.6),
      };
    }

    // It starts some hours ago. The daylight then moves on quickly until it is now.
    const early = (1 - start) ** 3;
    const sun = findSun(new Date());
    const view: View = {
      x: left + width / 2,
      y: top + width / 2,
      radius: width / 2,
      center: { ...center, longitude: center.longitude + early * 40 },
      sun: { ...sun, longitude: sun.longitude + early * 150 },
      clock,
      onLight: appearance === "day" || (appearance !== "night" && !darkSystem.matches),
    };
    earth.draw(view);
    canvas.dataset.ready = "";

    if (pin) {
      const { x, y, visibility } = findOnPage(pin, view);
      pinLabel.style.translate = `${x}px ${y}px`;
      pinLabel.style.opacity = String(visibility);
    }

    if (!noMotion.matches || isMoving) request = requestAnimationFrame(drawFrame);
  }

  function wake() {
    movesUntil = performance.now() + 1500;
    animate();
  }

  function handleLoss(event: Event) {
    // This asks the browser to bring the graphics back.
    event.preventDefault();
    earth = undefined;
  }

  async function load() {
    const size = window.innerWidth < 700 ? "small" : "large";
    // Without the Earth, the page simply has a plain background.
    earth = await createEarth(canvas, size, signal).catch(() => undefined);
    animate();
  }

  const resizing = new ResizeObserver(animate);
  resizing.observe(canvas);
  darkSystem.addEventListener("change", animate, { signal });
  noMotion.addEventListener("change", animate, { signal });
  // Some computers lose the picture while they sleep. Then everything has to be loaded again.
  canvas.addEventListener("webglcontextlost", handleLoss, { signal });
  canvas.addEventListener("webglcontextrestored", load, { signal });
  // Without motion, this keeps the daylight up to date.
  const everyMinute = setInterval(animate, 60_000);
  void load();

  function stop() {
    stopping.abort();
    cancelAnimationFrame(request);
    clearInterval(everyMinute);
    resizing.disconnect();
    earth?.dispose();
  }

  return { wake, stop };
}
