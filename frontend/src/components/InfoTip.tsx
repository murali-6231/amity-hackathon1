import React from "react";
import { HelpCircle } from "lucide-react";

export const InfoTip: React.FC<{ text: string }> = ({ text }) => (
  <span className="inline-flex items-center group relative cursor-help align-middle ml-1">
    <HelpCircle className="w-3.5 h-3.5 text-slate-400 hover:text-cyan-300 transition-colors" />
    <span className="pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity absolute bottom-full left-1/2 -translate-x-1/2 mb-1.5 w-60 p-2.5 rounded-lg bg-[#0c1320] border border-[#2d415f] text-slate-200 text-[11px] font-normal leading-snug shadow-xl z-40">
      {text}
    </span>
  </span>
);
