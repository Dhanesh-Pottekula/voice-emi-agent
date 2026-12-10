"use client";

import { useCallback, useEffect, useState } from "react";
import { Headphones } from "lucide-react";
import { AlreadyPaidModal } from "@/components/AlreadyPaidModal";
import { BorrowerTable } from "@/components/BorrowerTable";
import { CallConsole } from "@/components/CallConsole";
import { OutcomeViewer } from "@/components/OutcomeViewer";
import {
  ApiError,
  getCallOutcome,
  listBorrowers,
  resetSeed,
  simulatePayment,
  startCall,
  updateInstallmentStatus,
} from "@/lib/api";
import type {
  AlreadyPaidErrorDetails,
  BorrowerSummaryDTO,
  CallOutcomeRecordDTO,
  InstallmentStatus,
  StartCallResponseDTO,
} from "@/lib/types";

export default function HomePage() {
  const [borrowers, setBorrowers] = useState<BorrowerSummaryDTO[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [paidModalDetails, setPaidModalDetails] =
    useState<AlreadyPaidErrorDetails | null>(null);
  const [modalBusy, setModalBusy] = useState<boolean>(false);
  const [startingCallBorrowerId, setStartingCallBorrowerId] = useState<
    string | null
  >(null);
  const [activeCall, setActiveCall] = useState<{
    session: StartCallResponseDTO;
    borrowerName: string;
  } | null>(null);
  const [latestOutcome, setLatestOutcome] =
    useState<CallOutcomeRecordDTO | null>(null);

  const refreshBorrowers = useCallback(async () => {
    try {
      setLoading(true);
      const data = await listBorrowers();
      setBorrowers(data);
      setErrorBanner(null);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to load borrowers."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshBorrowers();
  }, [refreshBorrowers]);

  const handleStartCall = async (borrower: BorrowerSummaryDTO) => {
    setErrorBanner(null);
    setStartingCallBorrowerId(borrower.borrower_id);
    try {
      const session = await startCall({
        borrower_id: borrower.borrower_id,
        billing_month: borrower.installment.billing_month,
      });
      setLatestOutcome(null);
      setActiveCall({ session, borrowerName: borrower.full_name });
    } catch (err) {
      if (
        err instanceof ApiError &&
        err.status === 409 &&
        err.code === "EMI_ALREADY_PAID"
      ) {
        setPaidModalDetails(
          err.details as unknown as AlreadyPaidErrorDetails
        );
        return;
      }
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to start call."
      );
    } finally {
      setStartingCallBorrowerId(null);
    }
  };

  const handleResetAndRetest = async (details: AlreadyPaidErrorDetails) => {
    try {
      setModalBusy(true);
      await updateInstallmentStatus(details.installment_id, {
        status: "pending",
        clear_call_history: false,
        reason: "Reset from AlreadyPaidModal",
      });
      setPaidModalDetails(null);
      await refreshBorrowers();

      const session = await startCall({
        borrower_id: details.borrower_id,
        billing_month: details.billing_month,
      });
      const matched = borrowers.find(
        (b) => b.borrower_id === details.borrower_id
      );
      setLatestOutcome(null);
      setActiveCall({
        session,
        borrowerName: matched?.full_name ?? details.borrower_id,
      });
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to reset and start call."
      );
    } finally {
      setModalBusy(false);
    }
  };

  const handleChangeStatus = async (
    installmentId: string,
    status: InstallmentStatus,
    clearHistory: boolean
  ) => {
    try {
      setLoading(true);
      await updateInstallmentStatus(installmentId, {
        status,
        clear_call_history: clearHistory,
      });
      await refreshBorrowers();
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to update status."
      );
      setLoading(false);
    }
  };

  const handleSimulatePayment = async (installmentId: string) => {
    try {
      setLoading(true);
      await simulatePayment(installmentId);
      await refreshBorrowers();
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to simulate payment."
      );
      setLoading(false);
    }
  };

  const handleResetSeed = async () => {
    try {
      setLoading(true);
      await resetSeed();
      setLatestOutcome(null);
      await refreshBorrowers();
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to reset seed data."
      );
      setLoading(false);
    }
  };

  const handleCallEnded = useCallback(
    async (callSessionId: string) => {
      setActiveCall(null);
      try {
        const outcome = await getCallOutcome(callSessionId);
        setLatestOutcome(outcome);
      } catch {
        // outcome may still be finalizing if disconnected abruptly
      }
      await refreshBorrowers();
    },
    [refreshBorrowers]
  );

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <header className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <Headphones className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-slate-900">
              Lumen Finance — EMI Voice Agent Console
            </h1>
            <p className="text-xs text-slate-500">
              LiveKit WebRTC + Gemini 3.5 Flash Lite + Sarvam/Deepgram Bilingual Voice Pipeline
            </p>
          </div>
        </div>
      </header>

      {errorBanner && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {errorBanner}
        </div>
      )}

      {activeCall && (
        <CallConsole
          session={activeCall.session}
          borrowerName={activeCall.borrowerName}
          onCallEnded={handleCallEnded}
        />
      )}

      <BorrowerTable
        borrowers={borrowers}
        loading={loading}
        startingCallBorrowerId={startingCallBorrowerId}
        activeCallBorrowerId={activeCall?.session.borrower_id ?? null}
        onStartCall={handleStartCall}
        onChangeStatus={handleChangeStatus}
        onSimulatePayment={handleSimulatePayment}
        onResetSeed={handleResetSeed}
      />

      <OutcomeViewer outcome={latestOutcome} />

      <AlreadyPaidModal
        details={paidModalDetails}
        busy={modalBusy}
        onClose={() => setPaidModalDetails(null)}
        onResetAndRetest={handleResetAndRetest}
      />
    </main>
  );
}
