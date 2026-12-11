import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";
import { session } from "../auth/session";
import { kioskSession } from "../kiosk/kiosk-session";
import { portalSession } from "../portal/portal-session";

// jsdom may not implement modal dialogs.
if (!("showModal" in HTMLDialogElement.prototype)) {
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) {
      this.open = true;
    },
    close(this: HTMLDialogElement) {
      this.open = false;
    },
  });
}
window.scrollTo = () => {};
Element.prototype.scrollIntoView = () => {};

afterEach(() => {
  cleanup();
  session.end("logout");
  portalSession.leave();
  kioskSession.clear();
});
