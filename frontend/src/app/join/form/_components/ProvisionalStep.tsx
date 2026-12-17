"use client";

// 役割: 仮入会フォームの現在のステップを、ページ見出しのステップ表示とフォームで共有する

import { createContext, useContext, useState } from "react";
import StepLabel from "@/components/site/StepLabel";

export const PROVISIONAL_STEPS = ["基本情報の入力", "アンケート", "メール認証"] as const;

export type ProvisionalStepNumber = 1 | 2 | 3;

type ProvisionalStepContextValue = {
  step: ProvisionalStepNumber;
  setStep: (step: ProvisionalStepNumber) => void;
};

const ProvisionalStepContext = createContext<ProvisionalStepContextValue | null>(null);

export function ProvisionalStepProvider({ children }: { children: React.ReactNode }) {
  const [step, setStep] = useState<ProvisionalStepNumber>(1);
  return <ProvisionalStepContext.Provider value={{ step, setStep }}>{children}</ProvisionalStepContext.Provider>;
}

export function useProvisionalStep(): ProvisionalStepContextValue {
  const value = useContext(ProvisionalStepContext);
  if (!value) throw new Error("useProvisionalStep must be used inside ProvisionalStepProvider");
  return value;
}

export function ProvisionalStepLabel() {
  const { step } = useProvisionalStep();
  return <StepLabel current={step} total={PROVISIONAL_STEPS.length} label={PROVISIONAL_STEPS[step - 1]} />;
}
