"""
Curated evaluation query sets and landmark Deep-Dive PDF targets for arXiv-GPT.

All 16 suggested research topics from frontend/src/components/SearchBar.jsx
(`RESEARCH_TOPIC_POOL`) are included alongside 4 complementary domain topics
to form a balanced 20-query, 4-tier evaluation benchmark.
"""

from typing import TypedDict


class EvalQuery(TypedDict):
    query: str
    tier: str
    from_frontend_pool: bool


# 20 multi-domain queries (5 per tier); 16/20 match frontend SearchBar suggestion chips verbatim
EVAL_QUERIES: list[EvalQuery] = [
    # Tier A — LLM & Reasoning (5)
    {
        "query": "Parameter-Efficient Fine-Tuning with LoRA",
        "tier": "A_LLM",
        "from_frontend_pool": True,
    },
    {
        "query": "Retrieval-Augmented Generation (RAG) Architectures",
        "tier": "A_LLM",
        "from_frontend_pool": True,
    },
    {
        "query": "Mixture of Experts (MoE) in Large Language Models",
        "tier": "A_LLM",
        "from_frontend_pool": True,
    },
    {
        "query": "Reinforcement Learning from Human Feedback (RLHF)",
        "tier": "A_LLM",
        "from_frontend_pool": True,
    },
    {
        "query": "Test-Time Compute and Reasoning in LLMs",
        "tier": "A_LLM",
        "from_frontend_pool": True,
    },
    # Tier B — Vision & Generative Modeling (5)
    {
        "query": "Vision Transformers in Computer Vision",
        "tier": "B_Vision",
        "from_frontend_pool": True,
    },
    {
        "query": "Diffusion Models for Generative Image Synthesis",
        "tier": "B_Vision",
        "from_frontend_pool": True,
    },
    {
        "query": "Neural Radiance Fields and 3D Gaussian Splatting",
        "tier": "B_Vision",
        "from_frontend_pool": True,
    },
    {
        "query": "Multimodal Vision-Language Models",
        "tier": "B_Vision",
        "from_frontend_pool": False,
    },
    {
        "query": "Self-Supervised Contrastive Learning for Visual Representations",
        "tier": "B_Vision",
        "from_frontend_pool": False,
    },
    # Tier C — Systems, Robotics & Security (5)
    {
        "query": "Self-Driving Vehicles and Sensor Fusion",
        "tier": "C_Systems",
        "from_frontend_pool": True,
    },
    {
        "query": "Distributed Training and Pipeline Parallelism",
        "tier": "C_Systems",
        "from_frontend_pool": True,
    },
    {
        "query": "Zero-Knowledge Proofs in Decentralized Systems",
        "tier": "C_Systems",
        "from_frontend_pool": True,
    },
    {
        "query": "Autonomous Robot Navigation and SLAM",
        "tier": "C_Systems",
        "from_frontend_pool": True,
    },
    {
        "query": "Multi-Agent Reinforcement Learning Cooperation",
        "tier": "C_Systems",
        "from_frontend_pool": False,
    },
    # Tier D — Cross-Domain & Science (5)
    {
        "query": "Graph Neural Networks for Recommendation Systems",
        "tier": "D_Cross",
        "from_frontend_pool": True,
    },
    {
        "query": "State Space Models and Mamba Architectures",
        "tier": "D_Cross",
        "from_frontend_pool": True,
    },
    {
        "query": "Quantum Algorithms for Optimization Problems",
        "tier": "D_Cross",
        "from_frontend_pool": True,
    },
    {
        "query": "Mechanistic Interpretability in Deep Networks",
        "tier": "D_Cross",
        "from_frontend_pool": True,
    },
    {
        "query": "Protein Structure Prediction with Deep Learning",
        "tier": "D_Cross",
        "from_frontend_pool": False,
    },
]

# Controlled sequential vs asyncio.gather ablation subset (2 queries per tier = 8 queries)
ABLATION_QUERIES: list[EvalQuery] = [
    EVAL_QUERIES[0],   # A_LLM: LoRA
    EVAL_QUERIES[2],   # A_LLM: MoE
    EVAL_QUERIES[5],   # B_Vision: ViT
    EVAL_QUERIES[6],   # B_Vision: Diffusion
    EVAL_QUERIES[11],  # C_Systems: Distributed Training
    EVAL_QUERIES[12],  # C_Systems: Zero-Knowledge Proofs
    EVAL_QUERIES[15],  # D_Cross: GNN Recommendation
    EVAL_QUERIES[16],  # D_Cross: State Space Models & Mamba
]

# Over-constrained / cross-disciplinary queries designed to exercise the Critic -> Refine loop
CRITIC_TEST_QUERIES: list[str] = [
    "post-quantum zero-knowledge SNARK verification on FPGA hardware accelerators",
    "federated continual graph neural network pruning under differential privacy budgets",
    "spiking neuromorphic transformer quantization for autonomous underwater drone SLAM",
    "causal counterfactual diffusion policies for bimanual deformable object manipulation",
]

# Canonical arXiv papers for Full-PDF Deep Dive balanced slicing & richness evaluation
DEEP_DIVE_PAPERS: list[dict] = [
    {
        "arxiv_id": "1706.03762",
        "title": "Attention Is All You Need",
        "authors": ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar", "Jakob Uszkoreit"],
        "published": "2017-06-12",
        "category": "cs.CL",
        "url": "https://arxiv.org/pdf/1706.03762",
        "abstract": (
            "The dominant sequence transduction models are based on complex recurrent or convolutional "
            "neural networks that include an encoder and a decoder. The best performing models also connect "
            "the encoder and decoder through an attention mechanism. We propose a new simple network "
            "architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence "
            "and convolutions entirely. Experiments on two machine translation tasks show these models to "
            "be superior in quality while being more parallelizable and requiring significantly less time to "
            "train. Our model achieves 28.4 BLEU on the WMT 2014 English-to-German translation task, "
            "improving over the existing best results, including ensembles, by over 2 BLEU. On the WMT 2014 "
            "English-to-French translation task, our model establishes a new single-model state-of-the-art "
            "BLEU score of 41.8 after training for 3.5 days on eight GPUs, a small fraction of the training "
            "costs of the best models from the literature."
        ),
    },
    {
        "arxiv_id": "2106.09685",
        "title": "LoRA: Low-Rank Adaptation of Large Language Models",
        "authors": ["Edward J. Hu", "Yelong Shen", "Phillip Wallis", "Zeyuan Allen-Zhu"],
        "published": "2021-06-17",
        "category": "cs.CL",
        "url": "https://arxiv.org/pdf/2106.09685",
        "abstract": (
            "An important paradigm of natural language processing consists of large-scale pre-training on "
            "general domain data and adaptation to particular tasks or domains. As we pre-train larger models, "
            "full fine-tuning, which retrains all model parameters, becomes less feasible. Using GPT-3 175B as "
            "an example -- deploying independent instances of fine-tuned models, each with 175B parameters, is "
            "prohibitively expensive. We propose Low-Rank Adaptation, or LoRA, which freezes the pre-trained "
            "model weights and injects trainable rank decomposition matrices into each layer of the Transformer "
            "architecture, greatly reducing the number of trainable parameters for downstream tasks. Compared to "
            "GPT-3 175B fine-tuned with Adam, LoRA can reduce the number of trainable parameters by 10,000 times "
            "and the GPU memory requirement by 3 times. LoRA performs on-par or better than fine-tuning in model "
            "quality on RoBERTa, DeBERTa, GPT-2, and GPT-3, despite having fewer trainable parameters, a higher "
            "training throughput, and, unlike adapters, no additional inference latency."
        ),
    },
    {
        "arxiv_id": "2312.00752",
        "title": "Mamba: Linear-Time Sequence Modeling with Selective State Spaces",
        "authors": ["Albert Gu", "Tri Dao"],
        "published": "2023-12-01",
        "category": "cs.LG",
        "url": "https://arxiv.org/pdf/2312.00752",
        "abstract": (
            "Foundation models, now powering most of the exciting applications in deep learning, are almost "
            "universally based on the Transformer architecture and its core attention module. Many subquadratic-time "
            "architectures such as linear attention, gated convolution and recurrent models, and structured state "
            "space models (SSMs) have been developed to address Transformers' computational inefficiency on long "
            "sequences, but they have not performed as well as attention on important modalities such as language. "
            "We identify that a key weakness of such models is their inability to perform content-based reasoning, "
            "and make several improvements. First, simply letting the SSM parameters be functions of the input "
            "addresses their weakness with discrete modalities, allowing the model to selectively propagate or "
            "forget information along the sequence length dimension depending on the current token. Second, even "
            "though this change prevents the use of efficient convolutions, we design a hardware-aware parallel "
            "algorithm in recurrent mode. We integrate these selective SSMs into a simplified end-to-end neural "
            "network architecture without attention or even MLP blocks (Mamba). Mamba enjoys fast inference "
            "(5x higher throughput than Transformers) and linear scaling in sequence length, and its performance "
            "improves on real data up to million-length sequences."
        ),
    },
    {
        "arxiv_id": "2308.04079",
        "title": "3D Gaussian Splatting for Real-Time Radiance Field Rendering",
        "authors": ["Bernhard Kerbl", "Georgios Kopanas", "Thomas Leimkuehler", "George Drettakis"],
        "published": "2023-08-08",
        "category": "cs.GR",
        "url": "https://arxiv.org/pdf/2308.04079",
        "abstract": (
            "Radiance Field methods have recently revolutionized novel-view synthesis of scenes captured with "
            "multiple photos or videos. However, achieving high visual quality still requires neural networks "
            "that are costly to train and render, while recent faster methods inevitably trade off speed for "
            "quality. For unbounded and complete scenes and 1080p resolution rendering, no current method can "
            "achieve real-time display rates. We introduce three key elements that allow us to achieve "
            "state-of-the-art visual quality while maintaining competitive training times and importantly allow "
            "high-quality real-time (>= 30 fps) novel-view synthesis at 1080p resolution."
        ),
    },
]
