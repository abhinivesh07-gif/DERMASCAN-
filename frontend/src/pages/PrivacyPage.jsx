import React from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck, Lock, Trash2, Mail, AlertTriangle, ArrowLeft } from 'lucide-react';

export default function PrivacyPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6 py-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-navy-900">Privacy Policy &amp; Data Safety</h1>
          <p className="text-xs text-slate-500">
            DermaScan AI • Effective December 2026 • Google Play Store Compliance Disclosure
          </p>
        </div>
        <Link to="/" className="btn-secondary px-3 py-2 text-xs shrink-0">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back
        </Link>
      </div>

      <div className="med-card border-emerald-200 bg-emerald-50/70 p-5 flex items-start gap-3">
        <ShieldCheck className="h-5 w-5 shrink-0 text-emerald-700 mt-0.5" />
        <div className="space-y-1 text-xs leading-relaxed text-emerald-950">
          <p className="font-bold">Zero-Retention Photo Privacy Guarantee</p>
          <p>
            Uploaded or camera-captured skin photos are processed strictly in volatile server memory during analysis and immediately discarded. DermaScan AI does <strong>not</strong> save raw user photos or Grad-CAM image files to disk, does <strong>not</strong> expose an image gallery, and never shares user photos with third parties.
          </p>
        </div>
      </div>

      <div className="med-card p-6 space-y-5 text-xs sm:text-sm leading-relaxed text-slate-700">
        <section className="space-y-2">
          <h2 className="text-base font-bold text-navy-900 flex items-center gap-2">
            <Lock className="h-4 w-4 text-medical-600" />
            1. Data We Store (Strictly Account-Scoped)
          </h2>
          <ul className="list-disc ps-5 space-y-1">
            <li><strong>Account Information:</strong> Username, email address, bcrypt-hashed password, and email verification status.</li>
            <li><strong>Screening Summaries (No Photos):</strong> Prediction category, calibrated confidence score, image quality metrics (resolution, sharpness, brightness), optional pre-scan clinical symptom intake, SBAR summary, and timestamp.</li>
            <li><strong>Body Map Metadata (No Photos):</strong> Optional pin label, front/back coordinates, estimated diameter (mm), ABCDE flags, notes, and recheck date.</li>
            <li><strong>Assistant Chats:</strong> Saved conversation text and personal memories strictly isolated to your account.</li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-navy-900 flex items-center gap-2">
            <Mail className="h-4 w-4 text-medical-600" />
            2. Email OTP Verification &amp; Cloud Processing
          </h2>
          <p>
            One-time 6-digit verification codes (OTPs) are stored solely as HMAC-SHA256 digests with strict expiration and attempt limits. Optional cloud AI assistance uses encrypted HTTPS transport over Port 443 to deliver natural-language explanations and multilingual guidance.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-navy-900 flex items-center gap-2">
            <Trash2 className="h-4 w-4 text-medical-600" />
            3. Your Privacy Controls: Export &amp; Permanent Deletion
          </h2>
          <p>
            You can export all of your account data as JSON or permanently delete your account (immediately cascading deletion of all screening summaries, Body Map pins, chat history, and credentials) at any time from the <Link to="/auth" className="font-bold text-medical-700 underline">Account Settings</Link> page.
          </p>
        </section>

        <section className="rounded-xl border border-amber-200 bg-amber-50 p-4 flex items-start gap-2.5 text-amber-950">
          <AlertTriangle className="h-4.5 w-4.5 shrink-0 mt-0.5" />
          <div className="space-y-1 text-xs">
            <p className="font-bold">Educational Non-Diagnostic Medical Disclaimer</p>
            <p>
              DermaScan AI is an educational skin-health screening and dermatologist visit-preparation tool. It is <strong>not</strong> a medical device and does <strong>not</strong> provide a confirmed medical diagnosis, prescribe medication, or replace evaluation by a qualified dermatologist.
            </p>
          </div>
        </section>
      </div>
    </div>
  );
}
