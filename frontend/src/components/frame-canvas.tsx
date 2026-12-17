"use client";

import { useEffect, useRef, useState, type PointerEvent, type WheelEvent } from "react";
import { originalUrl } from "@/lib/api";
import type { Art, BleedFillMode, FrameTransform, PreparationFormat } from "@/types/api";

const PREVIEW_WIDTH = 800;

type Props = { art: Art; format: PreparationFormat; frame: FrameTransform; bleedFill?: BleedFillMode; onChange: (frame: FrameTransform) => void; disabled?: boolean };

function metrics(sourceWidth: number, sourceHeight: number, width: number, height: number, frame: FrameTransform) {
  const angle = frame.rotation_deg * Math.PI / 180;
  const cosine = Math.abs(Math.cos(angle));
  const sine = Math.abs(Math.sin(angle));
  const baseScale = Math.max(
    (cosine * width + sine * height) / sourceWidth,
    (sine * width + cosine * height) / sourceHeight,
  ) * frame.scale * 1.002;
  const resizedWidth = sourceWidth * baseScale;
  const resizedHeight = sourceHeight * baseScale;
  const rotatedWidth = cosine * resizedWidth + sine * resizedHeight;
  const rotatedHeight = sine * resizedWidth + cosine * resizedHeight;
  return { angle, cosine: Math.cos(angle), sine: Math.sin(angle), resizedWidth, resizedHeight, rotatedWidth, rotatedHeight };
}

function hasExposedArea(
  sourceWidth: number,
  sourceHeight: number,
  width: number,
  height: number,
  frame: FrameTransform,
): boolean {
  const m = metrics(sourceWidth, sourceHeight, width, height, frame);
  const extraX = Math.abs(m.rotatedWidth - width) / 2;
  const extraY = Math.abs(m.rotatedHeight - height) / 2;
  const left = (m.rotatedWidth - width) / 2 + frame.offset_x_norm * extraX;
  const top = (m.rotatedHeight - height) / 2 + frame.offset_y_norm * extraY;
  const corners: Array<[number, number]> = [[left, top], [left + width, top], [left, top + height], [left + width, top + height]];
  return !corners.every(([x, y]) => {
    const relativeX = x - m.rotatedWidth / 2;
    const relativeY = y - m.rotatedHeight / 2;
    const sourceX = m.cosine * relativeX + m.sine * relativeY;
    const sourceY = -m.sine * relativeX + m.cosine * relativeY;
    return Math.abs(sourceX) <= m.resizedWidth / 2 - 0.25 && Math.abs(sourceY) <= m.resizedHeight / 2 - 0.25;
  });
}

export function FrameCanvas({ art, format, frame, bleedFill = "neutral", onChange, disabled = false }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const imageRef = useRef<HTMLImageElement | null>(null);
  const frameRef = useRef(frame);
  frameRef.current = frame;
  const pointerRef = useRef<{ id: number; x: number; y: number } | null>(null);
  const [sourceSize, setSourceSize] = useState<{ width: number; height: number } | null>(null);
  const cutWidthMm = format.width_mm + 2 * format.bleed_mm;
  const cutHeightMm = (format.height_mm ?? format.width_mm) + 2 * format.bleed_mm;
  const canvasHeight = Math.max(120, Math.round(PREVIEW_WIDTH * cutHeightMm / cutWidthMm));

  useEffect(() => {
    const image = new Image();
    image.crossOrigin = "anonymous";
    image.onload = () => { imageRef.current = image; setSourceSize({ width: image.naturalWidth, height: image.naturalHeight }); };
    image.onerror = () => { imageRef.current = null; setSourceSize(null); };
    image.src = originalUrl(art);
    return () => { image.onload = null; image.onerror = null; };
  }, [art]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const image = imageRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;
    const width = PREVIEW_WIDTH;
    const height = canvasHeight;
    canvas.width = width;
    canvas.height = height;
    context.clearRect(0, 0, width, height);
    context.fillStyle = "#fafaf8";
    context.fillRect(0, 0, width, height);

    if (image && sourceSize) {
      if (bleedFill === "edge_extend") {
        const cover = metrics(sourceSize.width, sourceSize.height, width, height, { ...frame, scale: 1 });
        context.save();
        context.filter = "blur(24px)";
        context.translate(width / 2, height / 2);
        context.rotate(cover.angle);
        context.scale(cover.resizedWidth / sourceSize.width * 1.08, cover.resizedHeight / sourceSize.height * 1.08);
        context.drawImage(image, -sourceSize.width / 2, -sourceSize.height / 2);
        context.restore();
      }
      const m = metrics(sourceSize.width, sourceSize.height, width, height, frame);
      const translationX = -frame.offset_x_norm * Math.abs(m.rotatedWidth - width) / 2;
      const translationY = -frame.offset_y_norm * Math.abs(m.rotatedHeight - height) / 2;
      context.save();
      context.translate(width / 2 + translationX, height / 2 + translationY);
      context.rotate(m.angle);
      context.scale(m.resizedWidth / sourceSize.width, m.resizedHeight / sourceSize.height);
      context.drawImage(image, -sourceSize.width / 2, -sourceSize.height / 2);
      context.restore();
    }

    const drawGuide = (insetXmm: number, insetYmm: number, color: string) => {
      const x = insetXmm / cutWidthMm * width;
      const y = insetYmm / cutHeightMm * height;
      context.beginPath();
      if (format.shape === "circular") context.ellipse(width / 2, height / 2, width / 2 - x, height / 2 - y, 0, 0, Math.PI * 2);
      else context.rect(x, y, width - 2 * x, height - 2 * y);
      context.strokeStyle = color;
      context.lineWidth = 3;
      context.stroke();
    };
    drawGuide(1 / (width / cutWidthMm), 1 / (height / cutHeightMm), "#e5484d");
    drawGuide(format.bleed_mm, format.bleed_mm, "#f59e0b");
    drawGuide(format.bleed_mm + format.safe_margin_mm, format.bleed_mm + format.safe_margin_mm, "#16a34a");
  }, [art, bleedFill, canvasHeight, cutHeightMm, cutWidthMm, format, frame, sourceSize]);

  function pointerDown(event: PointerEvent<HTMLCanvasElement>) {
    if (disabled) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    pointerRef.current = { id: event.pointerId, x: event.clientX, y: event.clientY };
  }

  function pointerMove(event: PointerEvent<HTMLCanvasElement>) {
    if (disabled) return;
    const previous = pointerRef.current;
    if (!previous || previous.id !== event.pointerId || !sourceSize) return;
    const currentFrame = frameRef.current;
    const canvas = event.currentTarget;
    const bounds = canvas.getBoundingClientRect();
    const dx = (event.clientX - previous.x) * PREVIEW_WIDTH / bounds.width;
    const dy = (event.clientY - previous.y) * canvasHeight / bounds.height;
    const m = metrics(sourceSize.width, sourceSize.height, PREVIEW_WIDTH, canvasHeight, currentFrame);
    const overflowX = Math.abs(m.rotatedWidth - PREVIEW_WIDTH);
    const overflowY = Math.abs(m.rotatedHeight - canvasHeight);
    const next: FrameTransform = {
      ...currentFrame,
      offset_x_norm: overflowX ? Math.max(-1, Math.min(1, currentFrame.offset_x_norm - 2 * dx / overflowX)) : 0,
      offset_y_norm: overflowY ? Math.max(-1, Math.min(1, currentFrame.offset_y_norm - 2 * dy / overflowY)) : 0,
    };
    frameRef.current = next;
    onChange(next);
    pointerRef.current = { id: event.pointerId, x: event.clientX, y: event.clientY };
  }

  function pointerUp(event: PointerEvent<HTMLCanvasElement>) {
    pointerRef.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  }

  function zoomWithWheel(event: WheelEvent<HTMLCanvasElement>) {
    if (disabled) return;
    event.preventDefault();
    const currentFrame = frameRef.current;
    const next = { ...currentFrame, scale: Math.max(0.35, Math.min(4, currentFrame.scale * Math.exp(-event.deltaY * 0.001))) };
    frameRef.current = next;
    onChange(next);
  }

  const exposed = sourceSize ? hasExposedArea(sourceSize.width, sourceSize.height, PREVIEW_WIDTH, canvasHeight, frame) : false;

  return <div className="overflow-auto rounded-lg border border-line bg-[#fafaf8] p-2">
    <canvas
      ref={canvasRef}
      width={PREVIEW_WIDTH}
      height={canvasHeight}
      aria-label={`Editor de enquadramento para ${art.original_name}`}
      className={`mx-auto block h-auto max-h-[55vh] max-w-full touch-none rounded-md ${disabled ? "cursor-wait opacity-70" : "cursor-grab active:cursor-grabbing"}`}
      onPointerDown={pointerDown}
      onPointerMove={pointerMove}
      onPointerUp={pointerUp}
      onPointerCancel={pointerUp}
      onWheel={zoomWithWheel}
    />
    {!sourceSize && <p className="p-5 text-center text-xs text-slate-500">Carregando imagem original…</p>}
    {exposed && <p role="status" className="px-3 pb-2 text-center text-[11px] text-amber-800">{bleedFill === "edge_extend" ? "As bordas da própria imagem serão estendidas suavemente na sangria." : "Parte da área de corte ficará sem arte e receberá fundo neutro."}</p>}
  </div>;
}
