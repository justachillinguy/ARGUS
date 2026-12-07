import { ButtonHTMLAttributes } from 'react'
import { clsx } from 'clsx'

type Props = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'ghost' | 'danger'; size?: 'sm' | 'md' }
export function Button({ className, variant = 'primary', size = 'md', ...props }: Props) {
  return <button className={clsx('btn', `btn-${variant}`, `btn-${size}`, className)} {...props} />
}
