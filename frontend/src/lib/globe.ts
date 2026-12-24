/** Draws a desk globe: engraved land, with the daylight it has right now, in a brass mount. */

import { LAND } from "@/lib/land";

const DEGREE = Math.PI / 180;

/** The Earth's axis leans this far, which is why desk globes are mounted at an angle. */
const LEAN = 23.4 * DEGREE;

/** The degrees between two points of a line. More would make the lines look angular. */
const STEP = 4;

/** Degrees north of the equator and east of Greenwich. South and west are negative. */
export type Place = { latitude: number; longitude: number };

export type GlobeStyle = {
  ink: string;
  paper: string;
  brass: string;
  brassInk: string;
  font: string;
  /** How thick the land's lines are by day and by night. At 1 they touch each other. */
  day: number;
  night: number;
};

export type Globe = {
  /** The middle of the globe on the canvas, and its size. */
  x: number;
  y: number;
  radius: number;
  /** The longitude that faces the viewer. */
  longitude: number;
  /** How far the north pole tips towards the viewer, in degrees. */
  tilt: number;
  /** Where the sun is overhead. */
  sun: Place;
  pin?: Place & { label: string };
};

export function drawGlobe(context: CanvasRenderingContext2D, globe: Globe, style: GlobeStyle) {
  context.save();
  context.translate(globe.x, globe.y);

  // Everything here is drawn with a vertical axis, and the canvas is turned instead.
  context.save();
  context.rotate(LEAN);
  drawSea(context, globe, style);
  drawLand(context, globe, style);
  drawMount(context, globe, style);
  context.restore();

  if (globe.pin) drawPin(context, globe, globe.pin, style);
  context.restore();
}

/** An almost empty disc, a little darker at the edge so that it looks round. */
function drawSea(context: CanvasRenderingContext2D, { radius, tilt }: Globe, style: GlobeStyle) {
  const shade = context.createRadialGradient(0, 0, radius * 0.6, 0, 0, radius);
  shade.addColorStop(0, "transparent");
  shade.addColorStop(1, style.ink);

  context.beginPath();
  context.arc(0, 0, radius, 0, 2 * Math.PI);
  context.globalAlpha *= 0.12;
  context.fillStyle = shade;
  context.fill();
  context.globalAlpha /= 0.12;

  // The equator, the tropics and the polar circles.
  context.beginPath();
  for (const latitude of [-66.6, -23.4, 0, 23.4, 66.6]) {
    const height = Math.sin(latitude * DEGREE) * Math.cos(tilt * DEGREE);
    const width = Math.cos(latitude * DEGREE);
    const edge = visibleEdge(latitude, tilt) * DEGREE;
    context.moveTo(
      radius * width * Math.sin(-edge),
      radius * (width * Math.cos(edge) * Math.sin(tilt * DEGREE) - height),
    );
    context.ellipse(
      0,
      -radius * height,
      radius * width,
      radius * width * Math.sin(tilt * DEGREE),
      0,
      Math.PI / 2 + edge,
      Math.PI / 2 - edge,
      true,
    );
  }
  context.globalAlpha *= 0.22;
  context.strokeStyle = style.ink;
  context.lineWidth = 0.75;
  context.stroke();
  context.globalAlpha /= 0.22;
}

/**
 * One line for each degree of latitude, drawn only where there is land.
 *
 * Its thickness follows the sunlight. This is how engravers shade a picture with
 * a single color of ink.
 */
function drawLand(context: CanvasRenderingContext2D, globe: Globe, style: GlobeStyle) {
  const { radius, longitude, tilt, sun } = globe;
  const sinTilt = Math.sin(tilt * DEGREE);
  const cosTilt = Math.cos(tilt * DEGREE);
  const sinSun = Math.sin(sun.latitude * DEGREE);
  const cosSun = Math.cos(sun.latitude * DEGREE);
  const sunSide = Math.sin((sun.longitude - longitude) * DEGREE);
  const sunFront = Math.cos((sun.longitude - longitude) * DEGREE);
  // The lower edge of a line, kept until the upper edge is done. This runs thousands of
  // times for each frame, so it reuses one list instead of making new ones.
  const lowerEdge: number[] = [];

  context.beginPath();
  LAND.forEach((row, index) => {
    const latitude = index - 89.5;
    const sinLatitude = Math.sin(latitude * DEGREE);
    const cosLatitude = Math.cos(latitude * DEGREE);
    const edge = visibleEdge(latitude, tilt);

    // Both angles are in degrees to the right of the middle of the globe.
    function drawLine(from: number, to: number) {
      if (from >= to) return;
      const steps = Math.ceil((to - from) / STEP);

      for (let step = 0; step <= steps; step++) {
        const angle = (from + ((to - from) * step) / steps) * DEGREE;
        const side = Math.sin(angle);
        const front = Math.cos(angle);

        // 1 where the sun is overhead, 0 where it rises or sets, negative at night.
        const light = sinLatitude * sinSun + cosLatitude * cosSun * (front * sunFront + side * sunSide);
        const daylight = Math.min(Math.max((light + 0.1) / 0.45, 0), 1);
        const half = ((style.night + (style.day - style.night) * daylight) / 2) * DEGREE;

        // The middle of the line, and the way from there to its upper edge.
        const x = radius * cosLatitude * side;
        const y = radius * (cosLatitude * front * sinTilt - sinLatitude * cosTilt);
        const upX = -half * radius * sinLatitude * side;
        const upY = -half * radius * (sinLatitude * front * sinTilt + cosLatitude * cosTilt);

        if (step === 0) context.moveTo(x + upX, y + upY);
        else context.lineTo(x + upX, y + upY);
        lowerEdge.push(x - upX, y - upY);
      }

      while (lowerEdge.length > 0) {
        const y = lowerEdge.pop()!;
        const x = lowerEdge.pop()!;
        context.lineTo(x, y);
      }
      // No closePath() here: fill() closes each shape by itself, and closing hundreds of
      // them by hand takes the browser several times as long as all the rest.
    }

    for (let i = 0; i < row.length; i += 2) {
      const from = wrap(row[i] - longitude);
      const to = from + row[i + 1] - row[i];
      drawLine(Math.max(from, -edge), Math.min(to, edge));
      // Wide land can pass behind the globe and come into view again on the left.
      drawLine(Math.max(from, 360 - edge), Math.min(to, 360 + edge));
    }
  });

  // The lines fade out just before the edge, where they would run into each other.
  const fade = context.createRadialGradient(0, 0, radius * 0.86, 0, 0, radius);
  fade.addColorStop(0, style.ink);
  fade.addColorStop(1, "transparent");
  context.fillStyle = fade;
  context.fill();
}

/** The brass arm that holds the globe at its poles, with a mark every five degrees. */
function drawMount(context: CanvasRenderingContext2D, { radius, tilt }: Globe, style: GlobeStyle) {
  const arm = radius * 1.07;
  const thickness = radius * 0.038;
  const pole = radius * Math.cos(tilt * DEGREE);

  // The pins that go into the poles. The south pole itself is out of view.
  context.fillStyle = style.brass;
  context.fillRect(-thickness * 0.2, -arm, thickness * 0.4, arm - pole);
  context.fillRect(-thickness * 0.2, radius, thickness * 0.4, arm - radius);
  for (const end of [-1, 1]) {
    context.beginPath();
    context.arc(0, end * (arm + thickness * 0.9), thickness * 0.75, 0, 2 * Math.PI);
    context.fill();
  }

  context.beginPath();
  context.arc(0, 0, arm, -Math.PI / 2, Math.PI / 2);
  context.lineCap = "round";
  context.strokeStyle = style.brass;
  context.lineWidth = thickness;
  context.stroke();

  context.beginPath();
  const inside = arm - thickness * 0.5;
  for (let mark = -85; mark <= 85; mark += 5) {
    const outside = inside + thickness * (mark % 15 === 0 ? 0.6 : 0.35);
    const x = Math.cos(mark * DEGREE);
    const y = Math.sin(mark * DEGREE);
    context.moveTo(x * inside, y * inside);
    context.lineTo(x * outside, y * outside);
  }
  context.lineCap = "butt";
  context.strokeStyle = style.brassInk;
  context.lineWidth = Math.max(radius * 0.004, 0.75);
  context.stroke();
}

/** A brass pin with a name beside it. It is hidden while it is on the far side. */
function drawPin(
  context: CanvasRenderingContext2D,
  { radius, longitude, tilt }: Globe,
  pin: Place & { label: string },
  style: GlobeStyle,
) {
  const angle = (pin.longitude - longitude) * DEGREE;
  const up = Math.sin(pin.latitude * DEGREE);
  const out = Math.cos(pin.latitude * DEGREE);
  const nearness = up * Math.sin(tilt * DEGREE) + out * Math.cos(angle) * Math.cos(tilt * DEGREE);
  if (nearness <= 0) return;

  const flatX = radius * out * Math.sin(angle);
  const flatY = radius * (out * Math.cos(angle) * Math.sin(tilt * DEGREE) - up * Math.cos(tilt * DEGREE));
  const x = flatX * Math.cos(LEAN) - flatY * Math.sin(LEAN);
  const y = flatX * Math.sin(LEAN) + flatY * Math.cos(LEAN);

  context.save();
  context.globalAlpha *= Math.min(nearness * 4, 1);
  context.font = `600 16px ${style.font}`;
  context.textBaseline = "alphabetic";

  // A piece of plain paper keeps the name readable on top of the land.
  context.beginPath();
  context.roundRect(x - 13, y - 13, context.measureText(pin.label).width + 36, 26, 13);
  context.fillStyle = style.paper;
  context.fill();

  context.beginPath();
  context.arc(x, y, 6, 0, 2 * Math.PI);
  context.fillStyle = style.brass;
  context.fill();

  context.fillStyle = style.ink;
  context.fillText(pin.label, x + 13, y + 5);
  context.restore();
}

/** Where the sun is overhead at this moment. Close enough for a drawing: within a few degrees. */
export function findSun(date: Date): Place {
  const dayOfYear = (date.getTime() - Date.UTC(date.getUTCFullYear(), 0, 1)) / 86_400_000;
  const hour = date.getUTCHours() + date.getUTCMinutes() / 60;
  return {
    latitude: -23.4 * Math.cos(((dayOfYear + 10) / 365.25) * 2 * Math.PI),
    longitude: (12 - hour) * 15,
  };
}

/** How many degrees to each side of the middle a line of latitude stays in view. */
function visibleEdge(latitude: number, tilt: number): number {
  const reach = -Math.tan(latitude * DEGREE) * Math.tan(tilt * DEGREE);
  return Math.acos(Math.min(Math.max(reach, -1), 1)) / DEGREE;
}

/** Bring an angle into the range from -180 to 180 degrees. */
export function wrap(angle: number): number {
  return ((((angle + 180) % 360) + 360) % 360) - 180;
}
