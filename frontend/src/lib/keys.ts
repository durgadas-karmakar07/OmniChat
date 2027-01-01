/** The API keys that this browser tab holds, the models they unlock, and the model in use. */

import { ApiError, fetchModels, type Model } from "@/lib/api";
import { getProvider, PROVIDERS, type ProviderId } from "@/lib/providers";
import { createStore } from "@/lib/store";

export type Keys = Partial<Record<ProviderId, string>>;

/** A model together with the company that runs it. */
export type ChosenModel = Model & { provider: ProviderId };

// sessionStorage belongs to one browser tab. A key survives a refresh and is
// cleared when the tab is closed. It is never written anywhere else.
const keyName = (provider: ProviderId) => `omnichat.${provider}-key`;
const CHOICE_NAME = "omnichat.model";

const keyStore = createStore<Keys>(() => {
  const keys: Keys = {};
  for (const { id } of PROVIDERS) {
    const key = sessionStorage.getItem(keyName(id));
    if (key) keys[id] = key;
  }
  return keys;
});

const choiceStore = createStore<ChosenModel | null>(() =>
  JSON.parse(sessionStorage.getItem(CHOICE_NAME) ?? "null"),
);

/** A company's models, or the reason why they could not be listed. */
const listStore = createStore<Partial<Record<ProviderId, Model[] | ApiError>>>(() => ({}));

export const useKeys = keyStore.useValue;
export const useModelLists = listStore.useValue;

/** Check a key with its company, then save it and switch to one of the models it unlocks. */
export async function connectKey(provider: ProviderId, key: string) {
  const models = await fetchModels(provider, key);
  if (models.length === 0) throw new ApiError("no_models");

  sessionStorage.setItem(keyName(provider), key);
  keyStore.set({ ...keyStore.get(), [provider]: key });
  listStore.set({ ...listStore.get(), [provider]: models });

  const { firstModel } = getProvider(provider);
  chooseModel({ ...(models.find(({ id }) => id === firstModel.id) ?? models[0]), provider });
}

export function removeKey(provider: ProviderId) {
  sessionStorage.removeItem(keyName(provider));
  keyStore.set({ ...keyStore.get(), [provider]: undefined });
}

/** List the models of every saved key, except those that are already listed. */
export function loadModels() {
  for (const [provider, key] of Object.entries(keyStore.get()) as [ProviderId, string][]) {
    if (!key || Array.isArray(listStore.get()[provider])) continue;

    fetchModels(provider, key)
      .catch((error: ApiError) => error)
      .then((result) => listStore.set({ ...listStore.get(), [provider]: result }));
  }
}

export function chooseModel(model: ChosenModel) {
  sessionStorage.setItem(CHOICE_NAME, JSON.stringify(model));
  choiceStore.set(model);
}

/** The model that answers the next question. It is null when there is no key. */
export function useChosenModel(): ChosenModel | null | undefined {
  const keys = useKeys();
  const choice = choiceStore.useValue();

  if (!keys) return undefined;
  if (choice && keys[choice.provider]) return choice;

  // Nothing was chosen yet, or its key was removed. Use the first key there is.
  const provider = PROVIDERS.find(({ id }) => keys[id]);
  return provider ? { ...provider.firstModel, provider: provider.id } : null;
}

/** False only if this model is known not to see photos. */
export function useCanSeePhotos(model: ChosenModel | null | undefined): boolean {
  const lists = useModelLists();
  const list = model && lists?.[model.provider];
  const listed = Array.isArray(list) ? list.find(({ id }) => id === model?.id) : undefined;
  return (listed ?? model)?.sees_photos !== false;
}
