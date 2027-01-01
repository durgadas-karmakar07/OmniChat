import type { ChosenModel } from "@/lib/keys";

type BlindModelNoticeProps = {
  model: ChosenModel;
  onPickModel: () => void;
};

/** Shown before a question with photos goes to a model that can't look at them. */
export function BlindModelNotice({ model, onPickModel }: BlindModelNoticeProps) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-1 pl-3">
      <p className="pt-[0.2em]">{model.name} can&apos;t see photos.</p>
      <button type="button" className="button-text text-accent" onClick={onPickModel}>
        Choose another model
      </button>
    </div>
  );
}
