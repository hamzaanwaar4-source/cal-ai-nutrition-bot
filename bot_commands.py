
async def weekly_report_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show weekly report"""
    telegram_id = f"telegram:{update.effective_user.id}"
    user = await sync_to_async(lambda: UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first())()
    
    if not user:
        await update.message.reply_text("Send /start first.")
        return

    # Use the view logic
    from bot.views import WhatsAppWebhookView
    view = WhatsAppWebhookView()
    report = await sync_to_async(view.get_weekly_summary)(user)
    
    await update.message.reply_text(report, parse_mode='Markdown')

    # Also try to send chart?
    try:
         from bot.chart_service import generate_weekly_progress_chart
         chart_bytes = await sync_to_async(generate_weekly_progress_chart)(user)
         await context.bot.send_photo(chat_id=update.effective_chat.id, photo=chart_bytes, caption="Weekly Progress Chart 📉")
    except Exception as e:
         logger.error(f"Chart fail in report: {e}")
