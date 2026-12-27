import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";
const buttonVariants = cva("inline-flex items-center justify-center rounded-xl text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50", {
  variants: {
    variant: { default: "bg-accent text-white hover:bg-green-800", outline: "border border-stone-200 bg-white hover:bg-stone-50" },
    size: { default: "h-10 px-4", sm: "h-8 px-3" }
  },
  defaultVariants: { variant: "default", size: "default" }
});
export function Button({ className, variant, size, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants>) {
  return <button className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}
