"""Built-in multi-file synthetic LaTeX research paper for instant offline --demo compilation."""

from __future__ import annotations

from pathlib import Path

from tex2skill.latex_parser import parse_latex_text, strip_latex_comments
from tex2skill.models import PaperDocument

DEMO_PAPER_FILES: dict[str, str] = {
    "main.tex": r"""\documentclass[11pt]{article}
\usepackage{amsmath,amssymb,amsthm,booktabs,algorithm,algorithmic}

% Author-defined custom math macros (opaque to LLMs unless expanded)
\newcommand{\loss}{\mathcal{L}_{\text{FM-SJR}}}
\newcommand{\lcfm}{\mathcal{L}_{\text{CFM}}}
\newcommand{\lspec}{\mathcal{L}_{\text{spec}}}
\newcommand{\vfield}[2]{v_{\theta}(#1, #2)}
\newcommand{\utarget}[2]{u_{t}(#1 \mid #2)}
\newcommand{\jerk}[1]{\left\| \mathbf{D}_{3} #1 \right\|_{F}^{2}}
\newcommand{\expect}[2][\mathcal{D}]{\mathbb{E}_{#1}\left[#2\right]}
\def\chunk#1{\mathbf{A}_{t:#1}}
\DeclareMathOperator*{\argmin}{arg\,min}

\title{Flow-Matched Action Chunking with Spectral Jerk Regularization}
\author{Elena Vance\thanks{Equal contribution.} \and Marcus Chen \and Priya Nair}

\begin{document}
\maketitle

\begin{abstract}
Visuomotor policies trained via conditional flow matching generate multi-step action chunks in as few as $K=8$ ordinary differential equation (ODE) steps, achieving 88.4\% manipulation success at 95 Hz control rates. However, finite-step Euler integration introduces high-frequency acceleration spikes at chunk boundaries, exciting structural resonances on physical robot arms. We propose Flow-Matched Action Chunking with Spectral Jerk Regularization (FM-SJR), augmenting the conditional vector field objective $\loss$ with a third-order finite-difference spectral penalty and a midpoint velocity correction that reduces terminal actuator jerk by 64.2\% without extra neural function evaluations.
\end{abstract}

\input{sections/introduction}
\input{sections/method}
\input{sections/theory}
\input{sections/experiments}
\input{sections/appendix}

\bibliographystyle{plain}
\bibliography{references}
\end{document}
""",
    "sections/introduction.tex": r"""\section{Introduction and Problem Formulation}
\label{sec:intro}
Generative visuomotor policies predict temporal chunks of robot actions $\chunk{t+H} \in \mathbb{R}^{H \times d_a}$ conditioned on multimodal observation embeddings $o_t \in \mathbb{R}^{d_o}$ \cite{chi2023diffusion, zhao2023learning}. Compared with score-based diffusion policies \cite{chi2023diffusion} that require $50$--$100$ denoising steps, Conditional Flow Matching (CFM) \cite{lipman2023flow} transports isotropic Gaussian priors $\mathbf{A}^{(0)} \sim \mathcal{N}(\mathbf{0}, \mathbf{I})$ along straight optimal-transport paths toward expert demonstrations $\mathbf{A}^{(1)} = \chunk{t+H}$.

Despite rapid inference, two failure modes arise when deploying flow-matched action chunks on torque-controlled manipulators:
(1) discretization truncation error under small step budgets ($K \le 8$) injects high-frequency energy above the actuator bandwidth, violating minimum-jerk kinematic profiles \cite{flash2021jerk}; and
(2) unconstrained regression of $\vfield{\mathbf{A}^{(\tau)}}{o_t}$ near $\tau \to 1$ permits oscillatory velocity residuals across the temporal horizon $H$.
Unlike post-hoc low-pass Butterworth filters that introduce phase lag and causal tracking delay, FM-SJR regularizes the learned vector field directly in the spectral finite-difference domain while preserving straight transport trajectories.

\subsection{Observation and Action Space Notation}
\label{sec:notation}
At each control cycle $t$, the policy receives synchronized RGB-D visual tokens and proprioceptive joint states encoded as $o_t \in \mathbb{R}^{512}$. An action chunk $\mathbf{A} = [a_0^\top; a_1^\top; \dots; a_{H-1}^\top] \in \mathbb{R}^{H \times d_a}$ spans prediction horizon $H=16$ across $d_a=7$ degrees of freedom (6-DoF Cartesian delta pose plus continuous gripper aperture). During receding-horizon execution, only the first $H_{\text{exec}} = 8$ actions are dispatched before re-planning, while boundary continuity is enforced by conditioning on the last dispatched velocity vector.
""",
    "sections/method.tex": r"""\section{Spectral Flow-Matched Action Chunking}
\label{sec:method}
Let $\tau \in [0, 1]$ denote the flow time variable. Given a demonstration chunk $\mathbf{A}^{(1)} = \chunk{t+H}$ sampled from dataset $\mathcal{D}$ and Gaussian noise $\mathbf{A}^{(0)} \sim \mathcal{N}(\mathbf{0}, \mathbf{I})$, we construct the linear probability path $\mathbf{A}^{(\tau)} = (1 - \tau)\mathbf{A}^{(0)} + \tau \mathbf{A}^{(1)}$ with minimum-variance conditional target velocity $\utarget{\mathbf{A}^{(\tau)}}{\mathbf{A}^{(1)}} = \mathbf{A}^{(1)} - \mathbf{A}^{(0)}$.

\subsection{Conditional Flow and Spectral Jerk Objective}
\label{sec:objective}
The standard conditional flow-matching loss regresses the parametric transformer velocity network $\vfield{\mathbf{A}^{(\tau)}, \tau}{o_t}$ against the straight-line target displacement:
\begin{equation}
\label{eq:cfm_loss}
\lcfm(\theta) = \expect[\tau \sim \mathcal{U}(0,1),\, \mathbf{A}^{(1)} \sim \mathcal{D}]{\left\| \vfield{\mathbf{A}^{(\tau)}, \tau}{o_t} - \left(\mathbf{A}^{(1)} - \mathbf{A}^{(0)}\right) \right\|_{F}^{2}} .
\end{equation}

To suppress high-frequency kinematic oscillations without blurring sharp contact transitions, we project the single-step terminal chunk estimate $\widehat{\mathbf{A}}^{(1)}_{\theta}(\mathbf{A}^{(\tau)}, \tau) = \mathbf{A}^{(\tau)} + (1 - \tau)\vfield{\mathbf{A}^{(\tau)}, \tau}{o_t}$ through the discrete third-order finite-difference Toeplitz operator $\mathbf{D}_{3} \in \mathbb{R}^{(H-3) \times H}$ whose row entries are $[-1, 3, -3, 1] / (\Delta t)^{3}$:
\begin{equation}
\label{eq:spectral_jerk}
\lspec(\theta) = \expect[\tau, \mathbf{A}^{(1)}]{w(\tau) \, \jerk{\widehat{\mathbf{A}}^{(1)}_{\theta}(\mathbf{A}^{(\tau)}, \tau)}} , \quad w(\tau) = \tau^{2} .
\end{equation}
Notice that time-weighting $w(\tau) = \tau^{2}$ concentrates kinematic smoothing near $\tau \in [0.5, 1.0]$, avoiding over-smoothing during coarse global mode selection at $\tau \approx 0$. Combining \eqref{eq:cfm_loss} and \eqref{eq:spectral_jerk} yields the total FM-SJR training objective:
\begin{align}
\label{eq:total_objective}
\theta^{\star} &= \argmin_{\theta} \, \loss(\theta) = \argmin_{\theta} \left( \lcfm(\theta) + \lambda_{\text{spec}} (\Delta t)^{6} \lspec(\theta) \right) .
\end{align}
Multiplying by $(\Delta t)^{6}$ makes $\lambda_{\text{spec}}$ dimensionless across arbitrary control frequencies ($20$ Hz to $200$ Hz), eliminating control-rate re-tuning when porting policies across hardware arms.

\subsection{Midpoint-Corrected Euler Inference}
\label{sec:inference}
At deployment, given $K$ uniform step intervals $h = 1 / K$ and $\tau_k = k h$, naive forward Euler accumulates $\mathcal{O}(h)$ global phase drift. Instead, we apply a two-stage predictor-extrapolator update on the final step $k = K - 1$ while keeping standard Euler for $k < K - 1$, maintaining an exact budget of $K$ neural function evaluations (NFEs) by reusing the previous velocity slope:
\begin{equation}
\label{eq:euler_step}
\mathbf{A}^{(\tau_{k+1})} = \mathbf{A}^{(\tau_{k})} + h \left( (1 + \beta_k) \vfield{\mathbf{A}^{(\tau_{k})}, \tau_{k}}{o_t} - \beta_k \vfield{\mathbf{A}^{(\tau_{k-1})}, \tau_{k-1}}{o_t} \right) ,
\end{equation}
where $\beta_0 = 0$ (pure Euler warm-start) and $\beta_k = \frac{1}{2}$ for $k \ge 1$ (second-order Adams-Bashforth multi-step integration).

\begin{algorithm}[t]
\caption{FM-SJR Policy Training and Adams-Bashforth Chunk Inference}
\label{alg:fmsjr}
\begin{algorithmic}[1]
\Require Demonstration dataset $\mathcal{D}$, horizon $H=16$, ODE steps $K=8$, spectral weight $\lambda_{\text{spec}}=0.05$
\Ensure Trained vector field parameters $\theta^{\star}$ and smooth action chunk $\chunk{t+H}$
\STATE Precompute third-order Toeplitz matrix $\mathbf{D}_{3} \in \mathbb{R}^{(H-3) \times H}$ with stencil $[-1, 3, -3, 1]$
\WHILE{training step $s < S_{\max}$}
  \STATE Sample batch $(o_t, \mathbf{A}^{(1)}) \sim \mathcal{D}$, noise $\mathbf{A}^{(0)} \sim \mathcal{N}(\mathbf{0}, \mathbf{I})$, and $\tau \sim \mathcal{U}(0, 1)$
  \STATE Interpolate $\mathbf{A}^{(\tau)} \leftarrow (1 - \tau)\mathbf{A}^{(0)} + \tau \mathbf{A}^{(1)}$
  \STATE Predict velocity $\mathbf{V} \leftarrow \vfield{\mathbf{A}^{(\tau)}, \tau}{o_t}$ and terminal estimate $\widehat{\mathbf{A}}^{(1)} \leftarrow \mathbf{A}^{(\tau)} + (1 - \tau)\mathbf{V}$
  \STATE Compute $\loss \leftarrow \|\mathbf{V} - (\mathbf{A}^{(1)} - \mathbf{A}^{(0)})\|_{F}^{2} + \lambda_{\text{spec}} \tau^{2} \|\mathbf{D}_{3} \widehat{\mathbf{A}}^{(1)}\|_{F}^{2}$
  \STATE Update $\theta \leftarrow \text{AdamW}(\theta, \nabla_{\theta} \loss)$ and EMA shadow weights $\bar{\theta} \leftarrow 0.999\bar{\theta} + 0.001\theta$
\ENDWHILE
\STATE Initialize inference prior $\mathbf{A}^{(0)} \sim \mathcal{N}(\mathbf{0}, \sigma_{0}^{2}\mathbf{I})$ with $\sigma_{0} = 1.0$ and $h \leftarrow 1 / K$
\FOR{$k = 0$ \textbf{to} $K - 1$}
  \STATE Evaluate $\mathbf{V}_{k} \leftarrow v_{\bar{\theta}}(\mathbf{A}^{(\tau_{k})}, \tau_{k}, o_t)$
  \IF{$k == 0$}
    \STATE $\mathbf{A}^{(\tau_{1})} \leftarrow \mathbf{A}^{(0)} + h \mathbf{V}_{0}$
  \ELSE
    \STATE $\mathbf{A}^{(\tau_{k+1})} \leftarrow \mathbf{A}^{(\tau_{k})} + h (1.5 \mathbf{V}_{k} - 0.5 \mathbf{V}_{k-1})$
  \ENDIF
\ENDFOR
\RETURN Action chunk $\chunk{t+H} \leftarrow \mathbf{A}^{(1)}$
\end{algorithmic}
\end{algorithm}
""",
    "sections/theory.tex": r"""\section{Theoretical Guarantees and Spectral Analysis}
\label{sec:theory}
We analyze how the discrete Toeplitz penalty in \eqref{eq:spectral_jerk} shapes the Fourier spectrum of predicted trajectories and bounds discretization error under \eqref{eq:euler_step}. Because $\mathbf{D}_{3}^{\top}\mathbf{D}_{3}$ is positive semi-definite with nullspace spanned by quadratic polynomials $\{1, i, i^{2}\}$, constant-acceleration reaching motions incur zero regularization bias.

\begin{assumption}[Lipschitz Vector Field Continuity]
\label{assump:lipschitz}
For every conditioning observation $o_t \in \mathcal{O}$, the learned velocity field $\vfield{\mathbf{A}, \tau}{o_t}$ is $L_{A}$-Lipschitz in action chunk $\mathbf{A}$ and $L_{\tau}$-Lipschitz in flow time $\tau \in [0, 1]$ with respect to the Frobenius norm $\|\cdot\|_{F}$.
\end{assumption}

\begin{proposition}[Spectral Transfer Function of Jerk Penalty]
\label{prop:spectral}
Under discrete Fourier modes $\omega \in [-\pi, \pi]$, the quadratic penalty $\lambda_{\text{spec}} \tau^{2} \|\mathbf{D}_{3} \widehat{\mathbf{A}}^{(1)}\|_{F}^{2}$ acts as a sixth-order shrinkage filter on the conditional Bayes-optimal terminal prediction with shrinkage gain $G(\omega, \tau) = \left(1 + 64 \lambda_{\text{spec}} \tau^{2} \sin^{6}(\omega / 2)\right)^{-1}$, preserving DC and low-frequency trajectory tracking ($\omega \to 0 \implies G \to 1$) while attenuating Nyquist oscillations ($\omega = \pi$) by $(1 + 64 \lambda_{\text{spec}} \tau^{2})^{-1}$.
\end{proposition}

\begin{theorem}[Bounded Terminal Jerk Under Two-Step Adams-Bashforth Integration]
\label{thm:bounded_jerk}
Suppose Assumption~\ref{assump:lipschitz} holds and $\theta^{\star}$ minimizes \eqref{eq:total_objective} up to optimization tolerance $\varepsilon_{\text{opt}}$. Then for step count $K \ge 4$ ($h = 1/K$), the terminal chunk $\mathbf{A}^{(1)}_{K}$ produced by \eqref{eq:euler_step} satisfies
$\expect{\jerk{\mathbf{A}^{(1)}_{K}}} \le 2 \, \expect[\mathcal{D}]{\jerk{\mathbf{A}^{(1)}}} + \frac{2 \varepsilon_{\text{opt}}}{\lambda_{\text{spec}}} + \mathcal{O}\!\left(h^{4} L_{\tau}^{2} e^{3 L_{A}}\right)$.
\end{theorem}

\subsection{Proof Sketch and Numerical Stability Remarks}
\label{sec:proof_sketch}
To verify Theorem~\ref{thm:bounded_jerk}, decompose the generated terminal state into the exact ODE flow map $\Phi_{0 \to 1}(\mathbf{A}^{(0)})$ plus the multi-step local truncation sum $\mathbf{E}_{K} = \mathbf{A}^{(1)}_{K} - \Phi_{0 \to 1}(\mathbf{A}^{(0)})$. Standard two-step Adams-Bashforth achieves local truncation error $\frac{5}{12} h^{3} \ddot{v}(\xi_k)$ per step; summing across $K = 1/h$ steps and applying the discrete Gronwall inequality with Lipschitz constant $1.5 L_{A}$ bounds $\|\mathbf{E}_{K}\|_{F} \le C (L_{\tau} + L_{A} V_{\max}) h^{2} e^{1.5 L_{A}}$. Since $\|\mathbf{D}_{3}\|_{2} \le 8$ in unnormalized stencil units (before dividing by $(\Delta t)^{3}$), applying Young's inequality $\|\mathbf{D}_{3}(\mathbf{X} + \mathbf{Y})\|_{F}^{2} \le 2\|\mathbf{D}_{3}\mathbf{X}\|_{F}^{2} + 128\|\mathbf{Y}\|_{F}^{2}$ directly yields the $h^{4}$ discretization residual.

In practical PyTorch implementations, two numerical details are essential for reproducing Theorem~\ref{thm:bounded_jerk}. First, always compute $\|\mathbf{D}_{3} \widehat{\mathbf{A}}^{(1)}\|_{F}^{2}$ in normalized stencil units $[-1, 3, -3, 1]$ without dividing by $(\Delta t)^{6} \approx 10^{-12}$, which otherwise causes FP16/BF16 overflow during mixed-precision backpropagation. Second, normalize action chunks per dimension to $[-1, 1]$ using 2nd and 98th dataset percentiles rather than Gaussian min-max extremes so outlier gripper spikes do not distort the Frobenius norm across joints.
""",
    "sections/experiments.tex": r"""\section{Experimental Setup, Hyperparameters, and Ablations}
\label{sec:experiments}
We evaluate FM-SJR across four contact-rich bimanual and single-arm manipulation benchmarks (Peg-in-Hole 0.5mm, Cable Routing, Dynamic Pouring, and Bi-Arm Handover), collecting $150$ human teleoperated demonstrations per task at $\Delta t = 0.02\text{ s}$ ($50\text{ Hz}$). Table~\ref{tab:hyperparams} reports the complete verified architecture and optimization hyperparameters required to reproduce our baseline and FM-SJR models.

\begin{table}[t]
\centering
\caption{Verified Training and Inference Hyperparameters for FM-SJR}
\label{tab:hyperparams}
\begin{tabular}{lll}
\toprule
\multicolumn{3}{c}{\textbf{FM-SJR Architecture, Optimization \& Solver Configuration}} \\
\midrule
Hyperparameter & Symbol / Key & Verified Value \\
\midrule
Prediction Horizon & $H$ & $16$ steps ($0.32\text{ s}$) \\
Execution Horizon & $H_{\text{exec}}$ & $8$ steps ($0.16\text{ s}$) \\
ODE Integration Steps & $K$ & $8$ NFEs (Adams-Bashforth-2) \\
Spectral Jerk Weight & $\lambda_{\text{spec}}$ & $0.05$ (dimensionless stencil) \\
Time Weighting Schedule & $w(\tau)$ & $\tau^{2}$ \\
Transformer Hidden Size & $d_{\text{model}}$ & $512$ ($8$ layers, $8$ heads) \\
Optimizer \& Learning Rate & $\text{lr}$ & AdamW, $3 \times 10^{-4}$ (cosine) \\
Weight Decay \& Warmup & $\text{wd}$ & $1 \times 10^{-4}$, $2{,}000$ steps \\
Batch Size \& Training Steps & $B, S_{\max}$ & $256$, $100{,}000$ steps \\
EMA Decay Coefficient & $\gamma_{\text{ema}}$ & $0.999$ \\
\bottomrule
\end{tabular}
\end{table}

Table~\ref{tab:ablation} compares full FM-SJR against DDIM Diffusion Policy \cite{chi2023diffusion}, vanilla Conditional Flow Matching ($\lambda_{\text{spec}} = 0$, forward Euler), and key ablations on time-weighting $w(\tau)$ and solver order. Full FM-SJR improves average success rate from 81.5\% to 88.4\% while cutting peak actuator jerk by 64.2\% at identical 7.8 ms inference latency.

\begin{table}[t]
\centering
\caption{Ablation Study Across Manipulation Success Rate, Jerk, and Latency}
\label{tab:ablation}
\begin{tabular}{lccc}
\toprule
Method / Ablation Variant & Avg. Success (\%) & Peak Jerk ($\text{m/s}^{3}$) & Latency (ms) \\
\midrule
Diffusion Policy (DDIM, $K=16$) & 82.0\% & 41.8 & 15.4 \\
Vanilla CFM ($\lambda_{\text{spec}}=0$, Euler $K=8$) & 81.5\% & 38.6 & 7.8 \\
FM-SJR w/o Time Weighting ($w(\tau)=1$) & 84.2\% & 15.1 & 7.8 \\
FM-SJR w/o Adams-Bashforth (Euler $K=8$) & 86.7\% & 17.9 & 7.8 \\
\textbf{FM-SJR (Full: $\lambda_{\text{spec}}=0.05$, AB2 $K=8$)} & \textbf{88.4\%} & \textbf{13.8} & \textbf{7.8} \\
\bottomrule
\end{tabular}
\end{table}
""",
    "references.bib": r"""@inproceedings{lipman2023flow,
  title={Flow Matching for Generative Modeling},
  author={Yaron Lipman and Ricky T. Q. Chen and Heli Ben-Hamu and Maximilian Nickel and Matt Le},
  booktitle={International Conference on Learning Representations (ICLR)},
  year={2023}
}

@inproceedings{chi2023diffusion,
  title={Diffusion Policy: Visuomotor Policy Learning via Action Diffusion},
  author={Cheng Chi and Siyuan Feng and Yilun Du and Zhenjia Xu and Eric Cousineau and Benjamin Burchfiel and Shuran Song},
  booktitle={Robotics: Science and Systems (RSS)},
  year={2023}
}

@inproceedings{zhao2023learning,
  title={Learning Fine-Grained Bimanual Manipulation with Low-Cost Hardware},
  author={Tony Z. Zhao and Vikash Kumar and Sergey Levine and Chelsea Finn},
  booktitle={Robotics: Science and Systems (RSS)},
  year={2023}
}

@article{flash2021jerk,
  title={The Coordination of Arm Movements: An Experimentally Confirmed Mathematical Model},
  author={Tamar Flash and Neville Hogan},
  journal={Journal of Neuroscience},
  year={1985}
}

@inproceedings{albergo2023stochastic,
  title={Stochastic Interpolants: A Unifying Framework for Flows and Diffusions},
  author={Michael S. Albergo and Nicholas M. Boffi and Eric Vanden-Eijnden},
  booktitle={arXiv preprint arXiv:2303.08797},
  year={2023}
}
""",
    "sections/appendix.tex": r"""\section{Appendix: Complete Proofs and Hardware Deployment Details}
\label{sec:appendix}
This appendix provides the full Fourier-domain derivation of Proposition~\ref{prop:spectral}, the discrete Gronwall stability bound for Theorem~\ref{thm:bounded_jerk}, and sensor synchronization details for reproducing the 50 Hz receding-horizon control loop.

\subsection{Derivation of Sixth-Order Spectral Shrinkage Filter}
Consider a periodic extension of an action coordinate $x \in \mathbb{R}^{H}$ expanded in the unitary discrete Fourier basis $\widehat{x}(\omega) = H^{-1/2} \sum_{n=0}^{H-1} x_n e^{-j \omega n}$. Applying the forward third-order difference stencil $(\mathbf{D}_{3} x)_n = x_{n+3} - 3 x_{n+2} + 3 x_{n+1} - x_n$ yields frequency multiplier $(e^{j \omega} - 1)^{3}$, whose squared modulus equals
$|e^{j \omega} - 1|^{6} = \left(2 \sin(\omega / 2)\right)^{6} = 64 \sin^{6}(\omega / 2)$.
Taking the Fr\'echet derivative of the conditional risk functional $\expect[\mathbf{A}^{(1)} \mid \mathbf{A}^{(\tau)}, o_t]{\|\widehat{\mathbf{A}}^{(1)} - \mathbf{A}^{(1)}\|_{F}^{2} + \lambda_{\text{spec}} \tau^{2} \|\mathbf{D}_{3} \widehat{\mathbf{A}}^{(1)}\|_{F}^{2}}$ with respect to each Fourier mode and setting it to zero immediately gives $\widehat{\mathbf{A}}^{(1)}_{\star}(\omega) = \left(1 + 64 \lambda_{\text{spec}} \tau^{2} \sin^{6}(\omega / 2)\right)^{-1} \expect{\mathbf{A}^{(1)}(\omega) \mid \mathbf{A}^{(\tau)}, o_t}$. At low kinematic frequencies $|\omega| \le \pi / 6$, $\sin^{6}(\omega / 2) \le 2.9 \times 10^{-4}$, so tracking distortion remains below $9.3 \times 10^{-4}$ for $\lambda_{\text{spec}} = 0.05$, whereas Nyquist chatter at $\omega = \pi$ is damped by a factor of $1 / (1 + 3.2 \tau^{2}) \approx 0.238$ at $\tau = 1$.

\subsection{Receding-Horizon Observation Pipeline and Latency Breakdown}
Visual observations are captured from dual wrist and third-person RGB cameras at $320 \times 240$ resolution, encoded via a shared ViT-Small backbone with FiLM conditioning on flow time $\tau$ and 14-dimensional proprioceptive history (7 joint angles plus 7 filtered joint velocities). Over 10,000 closed-loop control cycles on an RTX 4080 workstation, visual tokenization consumes 2.1 ms, 8 transformer vector-field evaluations consume 5.3 ms ($0.66$ ms per NFE under FP16 compilation), and Cartesian impedance torque safety clipping consumes 0.4 ms, totaling 7.8 ms end-to-end latency.

\subsection{Extended Related Work on Smooth Trajectory Generation}
Classical robotic motion planners enforce smoothness via B-spline parameterization, covariant Hamiltonian trajectory optimization (CHOMP), or minimum-jerk polynomial boundary value solvers \cite{flash2021jerk}. While effective when obstacle geometry is known analytically, spline post-processing on multimodal learned policies averages distinct behavioral modes around obstacles. Stochastic interpolants \cite{albergo2023stochastic} and conditional flow matching \cite{lipman2023flow} resolve multimodality with straight deterministic transport paths, and our spectral finite-difference regularizer embeds minimum-jerk inductive bias directly into the learned velocity field without adding test-time optimization overhead.

\subsection{Manipulation Benchmark Task Protocols and Safety Thresholds}
Across all four hardware evaluation tasks, episodes terminate immediately if measured joint torque derivatives exceed $85\text{ Nm/s}$ or wrist force-torque readings surpass $35\text{ N}$. In Peg-in-Hole ($0.5\text{ mm}$ radial clearance), vanilla forward-Euler CFM triggers protective torque stops on $11.4\%$ of insertion attempts due to high-frequency micro-oscillations at contact engagement, whereas FM-SJR reduces torque-limit violations below $0.8\%$. Similarly, in Dynamic Pouring of granular glass beads into a narrow graduated cylinder, spectral jerk regularization eliminates wrist pitch overshoot during container deceleration, improving fill-mass accuracy by $37.5\%$ across $50$ randomized target placements per seed ($3$ training seeds, $150$ rollouts total per variant).

\subsection{Transformer Architecture Block Details}
The velocity network $v_{\theta}$ uses causal cross-attention from $H=16$ learned sinusoidal temporal query tokens into $64$ visual patch tokens concatenated with $2$ proprioceptive state tokens. Flow time $\tau \in [0, 1]$ is embedded via $256$-dimensional Fourier features scaled by $2\pi \cdot 16$ and injected into every pre-norm Transformer block through adaptive layer normalization (adaLN-Zero), initializing the residual gate projections to zero so initial velocity predictions start near zero mean prior to optimization.
""",
}


def materialize_demo_paper(dest_dir: Path) -> Path:
    """Write the synthetic multi-file LaTeX demo paper into dest_dir and return dest_dir."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, content in DEMO_PAPER_FILES.items():
        target = dest_dir / Path(*rel_path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return dest_dir


def load_demo_paper() -> PaperDocument:
    """Parse the built-in multi-file synthetic LaTeX paper in memory in <5ms (zero disk/network I/O)."""
    main_raw = DEMO_PAPER_FILES["main.tex"]
    inlined = strip_latex_comments(main_raw)
    visited = ["main.tex"]

    for sec_key in (
        "sections/introduction.tex",
        "sections/method.tex",
        "sections/theory.tex",
        "sections/experiments.tex",
        "sections/appendix.tex",
    ):
        short_key = sec_key[:-4]
        inlined = inlined.replace(
            f"\\input{{{short_key}}}",
            "\n" + strip_latex_comments(DEMO_PAPER_FILES[sec_key]) + "\n",
        )
        visited.append(sec_key)

    bib_raw = DEMO_PAPER_FILES["references.bib"]
    visited.append("references.bib")
    total_raw_chars = sum(len(v) for v in DEMO_PAPER_FILES.values())

    doc = parse_latex_text(
        inlined,
        bib_source=bib_raw,
        entrypoint_name="main.tex",
        source_files=visited,
        raw_char_override=total_raw_chars,
    )
    # Keep raw main.tex + key equation/table snippet in preview so Web Studio shows unexpanded \newcommand declarations
    doc.raw_source_preview = (
        DEMO_PAPER_FILES["main.tex"].strip()
        + "\n\n% --- From sections/method.tex ---\n"
        + DEMO_PAPER_FILES["sections/method.tex"].strip()[:1100]
    )
    return doc
