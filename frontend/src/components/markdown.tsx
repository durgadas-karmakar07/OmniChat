import { memo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

const components: Components = {
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ),
  // Loading an image sends a request to whatever address the model wrote.
  // Show a link instead, so nothing is requested until the reader clicks it.
  img: ({ src, alt }) => (
    <a href={String(src)} target="_blank" rel="noopener noreferrer">
      {alt || "Image"}
    </a>
  ),
};

/**
 * Render an answer written in Markdown.
 *
 * There is no raw-HTML plugin here on purpose: HTML in an answer is shown as
 * text, so a model can never run a script on this page.
 *
 * memo skips the work for finished answers while a new one is streaming in.
 */
export const Markdown = memo(function Markdown({ text }: { text: string }) {
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeHighlight]}
        components={components}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
});
