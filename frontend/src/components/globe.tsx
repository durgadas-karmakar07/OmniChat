"use client";

import { useEffect, useRef } from "react";

import { drawGlobe, findSun, wrap, type Globe as GlobeState, type GlobeStyle, type Place } from "@/lib/globe";

type GlobeProps = {
  /** The place to turn to. Without one, the globe keeps turning slowly. */
  pin?: Place & { label: string };
  /** True while a chat is open. The globe then fades and only follows the cursor. */
  quiet: boolean;
};

/** The globe behind the page. It follows the cursor a little, like a real one that is touched. */
export function Globe({ pin, quiet }: GlobeProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const goalRef = useRef({ pin, quiet });
  const wakeRef = useRef(() => {});

  useEffect(() => {
    goalRef.current = { pin, quiet };
    wakeRef.current();
  }, [pin, quiet]);

  useEffect(() => {
    const canvas = canvasRef.current!;
    const { animate, stop } = startGlobe(canvas, () => goalRef.current);
    wakeRef.current = animate;
    return stop;
  }, []);

  return <canvas ref={canvasRef} aria-hidden="true" className="absolute inset-0 size-full" />;
}

/**
 * Where the globe sits on a canvas of this size, and how strong its colors are.
 * The welcome text in globals.css leaves room for it with the same numbers.
 * `pinAngle` is how far to the left of the middle a pin comes to rest, in degrees.
 */
function placeGlobe(width: number, height: number, quiet: boolean) {
  if (width < 1000) {
    // There is no room beside the welcome text, so the globe is a pale picture behind it.
    const radius = Math.min(width * 0.6, height * 0.36);
    return { x: width * 0.7, y: height * 0.3, radius, strength: 0.3, pinAngle: 40 };
  }
  // At the right, with room for the brass arm, and clear of the welcome text.
  const radius = Math.min(width * 0.25, height * 0.385);
  return { x: width * 0.97 - radius * 1.1, y: height * 0.42, radius, strength: quiet ? 0.45 : 1, pinAngle: 8 };
}

/** Move a value towards its goal, quickly at first and then ever more slowly. */
function approach(value: number, goal: number, seconds: number, slowness: number) {
  return goal + (value - goal) * Math.exp(-seconds / slowness);
}

function startGlobe(canvas: HTMLCanvasElement, getGoal: () => GlobeProps) {
  const context = canvas.getContext("2d")!;
  const noMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const darkMode = window.matchMedia("(prefers-color-scheme: dark)");

  const now: GlobeState & { strength: number } = {
    x: 0,
    y: 0,
    radius: 0,
    strength: 0,
    // Start with the side of the Earth where the user is, going by their time zone.
    longitude: -new Date().getTimezoneOffset() / 4,
    tilt: 12,
    sun: findSun(new Date()),
  };
  /** Where the globe would rest if there were no cursor. */
  let restingLongitude = now.longitude;
  /** The cursor's place on the page, from -1 to 1 in both directions. */
  const cursor = { x: 0, y: 0 };

  let style = readStyle();
  let request = 0;
  let previousTime = 0;

  function readStyle(): GlobeStyle {
    const css = getComputedStyle(canvas);
    return {
      ink: css.getPropertyValue("--ink"),
      paper: css.getPropertyValue("--paper"),
      brass: css.getPropertyValue("--brass"),
      brassInk: css.getPropertyValue("--brass-ink"),
      font: css.fontFamily,
      // More ink makes light paper darker, but a dark page brighter.
      ...(darkMode.matches ? { day: 0.62, night: 0.16 } : { day: 0.26, night: 0.66 }),
    };
  }

  function animate() {
    if (request) return;
    previousTime = performance.now();
    request = requestAnimationFrame(drawFrame);
  }

  function drawFrame(time: number) {
    request = 0;
    const { pin, quiet } = getGoal();
    const { width, height } = canvas.getBoundingClientRect();
    const seconds = Math.min((time - previousTime) / 1000, 0.1);
    previousTime = time;

    const { pinAngle, strength, ...place } = placeGlobe(width, height, quiet);
    const isTurning = !pin && !quiet && !noMotion.matches;
    if (isTurning) restingLongitude -= seconds * 2.5;
    // Turn whichever way is shorter.
    else if (pin) restingLongitude = now.longitude + wrap(pin.longitude + pinAngle - now.longitude);

    const goal = {
      strength,
      longitude: restingLongitude - cursor.x * 14,
      tilt: 12 + cursor.y * 7,
    };

    // The first frame has nothing to move from.
    const jump = noMotion.matches || now.radius === 0;
    Object.assign(now, place);
    let distance = 0;
    for (const name of ["strength", "longitude", "tilt"] as const) {
      now[name] = jump ? goal[name] : approach(now[name], goal[name], seconds, 0.45);
      distance += Math.abs(goal[name] - now[name]);
    }

    const pixelRatio = Math.min(window.devicePixelRatio, 2);
    if (canvas.width !== Math.round(width * pixelRatio) || canvas.height !== Math.round(height * pixelRatio)) {
      canvas.width = Math.round(width * pixelRatio);
      canvas.height = Math.round(height * pixelRatio);
    }
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, width, height);
    context.globalAlpha = now.strength;
    drawGlobe(context, { ...now, pin: quiet ? undefined : pin }, style);

    // Rest when nothing moves, so that an open page does not use the processor for nothing.
    if (isTurning || distance > 0.02) request = requestAnimationFrame(drawFrame);
  }

  function followCursor(event: PointerEvent) {
    if (noMotion.matches || event.pointerType === "touch") return;
    cursor.x = (event.clientX / window.innerWidth) * 2 - 1;
    cursor.y = (event.clientY / window.innerHeight) * 2 - 1;
    animate();
  }

  function changeColors() {
    style = readStyle();
    animate();
  }

  function moveSun() {
    now.sun = findSun(new Date());
    animate();
  }

  const resizing = new ResizeObserver(animate);
  resizing.observe(canvas);
  window.addEventListener("pointermove", followCursor);
  darkMode.addEventListener("change", changeColors);
  noMotion.addEventListener("change", animate);
  const everyMinute = setInterval(moveSun, 60_000);
  // The label needs the page's own font, which may still be loading.
  void document.fonts.ready.then(animate);

  function stop() {
    cancelAnimationFrame(request);
    clearInterval(everyMinute);
    resizing.disconnect();
    window.removeEventListener("pointermove", followCursor);
    darkMode.removeEventListener("change", changeColors);
    noMotion.removeEventListener("change", animate);
  }

  return { animate, stop };
}
