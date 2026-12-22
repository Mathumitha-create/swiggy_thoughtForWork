"use client";
import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  return (
    <Dialog.Root open onOpenChange={close}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/40 z-20" />
        <Dialog.Content
          aria-describedby={undefined}
          className="modal fixed z-30 rounded-3xl bg-white p-7 shadow-xl"
        >
          <Dialog.Title>{title}</Dialog.Title>
          <Dialog.Close aria-label="Close" className="absolute right-6 top-7">
            <X />
          </Dialog.Close>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
