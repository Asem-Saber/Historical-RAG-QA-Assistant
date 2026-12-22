import * as Primitive from '@radix-ui/react-dialog'
import type { ReactNode } from 'react'

const WIDTH = {
  md: 'w-[min(32rem,calc(100vw-2rem))]',
  lg: 'w-[min(52rem,calc(100vw-2rem))]',
  xl: 'w-[min(68rem,calc(100vw-2rem))] h-[min(52rem,calc(100vh-4rem))]',
} as const

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description?: string
  size?: keyof typeof WIDTH
  children: ReactNode
}

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  size = 'md',
  children,
}: Props) {
  return (
    <Primitive.Root open={open} onOpenChange={onOpenChange}>
      <Primitive.Portal>
        <Primitive.Overlay className="bg-ink/25 fixed inset-0 z-40 backdrop-blur-[1px]" />
        <Primitive.Content
          className={`bg-paper border-ink/15 rise fixed top-1/2 left-1/2 z-40 flex max-h-[calc(100vh-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col border shadow-[0_24px_60px_-24px_rgba(26,23,20,0.45)] ${WIDTH[size]}`}
        >
          <header className="border-rule shrink-0 border-b px-6 py-4">
            <Primitive.Title className="font-read text-xl">{title}</Primitive.Title>
            {description ? (
              <Primitive.Description className="text-ink-3 mt-1 text-sm">
                {description}
              </Primitive.Description>
            ) : (
              <Primitive.Description className="sr-only">{title}</Primitive.Description>
            )}
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">{children}</div>
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  )
}
