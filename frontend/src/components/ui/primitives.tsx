import React from 'react';
import { cn } from '../../lib/utils';

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'default' | 'medical' | 'outline' | 'ghost' | 'destructive';
  size?: 'sm' | 'md' | 'lg';
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = 'default', size = 'md', ...props }, ref) => {
    const variants: Record<string, string> = {
      default: 'bg-navy-900 text-white hover:bg-navy-800 shadow-sm',
      medical: 'bg-medical-600 text-white hover:bg-medical-700 shadow-sm',
      outline: 'border border-slate-300 bg-white text-navy-900 hover:bg-medical-50 hover:border-medical-300 shadow-sm',
      ghost: 'text-slate-700 hover:bg-slate-100 hover:text-navy-900',
      destructive: 'border border-red-200 bg-red-50 text-red-700 hover:bg-red-100',
    };
    const sizes: Record<string, string> = {
      sm: 'px-3 py-1.5 text-xs rounded-lg',
      md: 'px-4 py-2.5 text-sm rounded-xl',
      lg: 'px-6 py-3 text-base rounded-xl',
    };
    return (
      <button
        ref={ref}
        className={cn(
          'inline-flex max-w-full items-center justify-center gap-2 font-semibold leading-snug transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-medical-500 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed',
          variants[variant],
          sizes[size],
          className
        )}
        {...props}
      />
    );
  }
);
Button.displayName = 'Button';

export const Card: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div
    className={cn(
      'min-w-0 rounded-2xl border border-slate-200/85 bg-white shadow-card transition-all duration-200',
      className
    )}
    {...props}
  />
);

export const CardHeader: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div className={cn('flex flex-col space-y-1 p-5 border-b border-slate-100 min-w-0', className)} {...props} />
);

export const CardTitle: React.FC<React.HTMLAttributes<HTMLHeadingElement>> = ({ className, ...props }) => (
  <h3 className={cn('text-base font-bold tracking-tight leading-snug break-words text-navy-900', className)} {...props} />
);

export const CardDescription: React.FC<React.HTMLAttributes<HTMLParagraphElement>> = ({ className, ...props }) => (
  <p className={cn('text-xs leading-relaxed break-words text-slate-500', className)} {...props} />
);

export const CardContent: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div className={cn('p-5 min-w-0', className)} {...props} />
);

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: 'default' | 'medical' | 'success' | 'warning' | 'danger' | 'outline';
}

export const Badge: React.FC<BadgeProps> = ({ className, variant = 'default', ...props }) => {
  const styles: Record<string, string> = {
    default: 'bg-navy-900 text-white',
    medical: 'bg-medical-100 text-medical-800 border border-medical-200',
    success: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
    warning: 'bg-amber-50 text-amber-800 border border-amber-200',
    danger: 'bg-red-50 text-red-700 border border-red-200',
    outline: 'bg-white text-slate-700 border border-slate-300',
  };
  return (
    <span
      className={cn(
        'inline-flex max-w-full items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold leading-normal',
        styles[variant],
        className
      )}
      {...props}
    />
  );
};

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => (
    <input
      ref={ref}
      className={cn(
        'flex w-full min-w-0 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-start text-sm leading-normal text-navy-900 placeholder:text-slate-400 focus:border-medical-500 focus:outline-none focus:ring-2 focus:ring-medical-500/20 disabled:opacity-50',
        className
      )}
      {...props}
    />
  )
);
Input.displayName = 'Input';

/**
 * Reusable directional-isolation wrapper for numeric tokens, percentages, IDs,
 * and clinical category codes embedded inside RTL Urdu text.
 */
export const BidiIsolate: React.FC<React.HTMLAttributes<HTMLSpanElement>> = ({
  className,
  dir = 'ltr',
  ...props
}) => <span dir={dir} className={cn('bidi-isolate', className)} {...props} />;
