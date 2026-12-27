import { type ReactNode, type SubmitEvent, useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { Icon } from "./Icon";

type Props = {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode; // the main button and any problem, always in view
  isWide?: boolean;
  onSubmit?: (event: SubmitEvent<HTMLFormElement>) => void; // makes the window a form
  onChange?: () => void;
  hasChanges?: boolean; // then it asks before it closes
};

/** Every window in the app. The title, the X and the main button stay in view, and only the
 * middle scrolls. It closes with the X, with a click outside and with Esc. */
export function Window({ title, onClose, children, footer, isWide, onSubmit, onChange, hasChanges }: Props) {
  const box = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    box.current?.showModal();
  }, []);

  const mayClose = () => !hasChanges || confirm("Close without saving your changes?");
  const close = () => mayClose() && box.current?.close();

  const inside = (
    <>
      <header>
        <h2>{title}</h2>
        <button type="button" aria-label="Close" onClick={close}>
          <Icon name="close" />
        </button>
      </header>
      <div className="scroll">{children}</div>
      {footer && <footer>{footer}</footer>}
    </>
  );
  // Outside the page's own boxes, so their styles don't change the window.
  return createPortal(
    <dialog
      ref={box}
      className={isWide ? "wide" : ""}
      // React also tells a window when one inside it closes. Only listen to our own.
      onClose={(event) => event.target === box.current && onClose()}
      aria-label={title}
      // The window's own box is fully covered by what is in it, so this is a press outside.
      onPointerDown={(event) => event.target === box.current && close()}
      onCancel={(event) => !mayClose() && event.preventDefault()} // the Esc key
    >
      {onSubmit ? (
        <form onSubmit={onSubmit} onChange={onChange}>
          {inside}
        </form>
      ) : (
        <div>{inside}</div>
      )}
    </dialog>,
    document.body,
  );
}
