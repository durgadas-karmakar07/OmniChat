import type { ChosenModel } from "@/lib/keys";
import { getProvider } from "@/lib/providers";

/** A model's name, with the company behind it unless the name already says it. */
export function ModelName({ model }: { model: ChosenModel }) {
  const company = getProvider(model.provider).name;
  const isObvious = model.name.toLowerCase().includes(company.toLowerCase());
  return (
    <>
      <span className="font-semibold">{model.name}</span>
      {!isObvious && <span className="font-normal text-muted"> {company}</span>}
    </>
  );
}
