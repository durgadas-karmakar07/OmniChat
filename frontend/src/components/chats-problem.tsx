import { Icon } from "@/components/icons";
import { explainProblem, type ApiError } from "@/lib/api";
import { loadChats } from "@/lib/chats";

/** Says that the list of chats couldn't be loaded, and offers to try again. */
export function ChatsProblem({ problem }: { problem: ApiError }) {
  return (
    <div role="alert" className="notice">
      <p>Your chats couldn&apos;t be loaded. {explainProblem(problem.code, "OmniChat")}</p>
      <button type="button" className="button-text -ml-3" onClick={() => void loadChats()}>
        <Icon name="retry" />
        Try again
      </button>
    </div>
  );
}
