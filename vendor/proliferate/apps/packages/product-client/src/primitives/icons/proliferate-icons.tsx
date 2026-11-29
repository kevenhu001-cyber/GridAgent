import type { IconProps } from "./types";

// Keep the existing icon exports so the retained workbench needs no layout
// or consumer migration. All product marks use the original GridAgent asset.
const logo = new URL("../../assets/gridagent-logo.webp", import.meta.url).href;

export function ProliferateIcon({ className, ...props }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 256 256" xmlns="http://www.w3.org/2000/svg" {...props}>
      <image href={logo} width="256" height="256" preserveAspectRatio="xMidYMid meet" />
    </svg>
  );
}

function AnimatedGridAgentMark({ className, ...props }: IconProps) {
  return <ProliferateIcon className={`${className ?? ""} motion-safe:animate-pulse`} {...props} />;
}

export function ProliferateIconLoading(props: { className?: string }) {
  return <AnimatedGridAgentMark {...props} />;
}

export const ProliferateIconSnakeSpiralIn = AnimatedGridAgentMark;
export const ProliferateIconSnakeSpiralOut = AnimatedGridAgentMark;
export const ProliferateIconSnakeSpokes = AnimatedGridAgentMark;
export const ProliferateIconSnakeBounce = AnimatedGridAgentMark;
export const ProliferateIconAssemble = ProliferateIconSnakeSpiralIn;
export const BlockIcon = ProliferateIcon;
export const RippleLogo = AnimatedGridAgentMark;
